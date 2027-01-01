import os
import shutil
import re
import struct

BASE_DIR = os.environ.get("MEDIA_BASE_DIR", os.path.expanduser("~"))
source_paths = [
    os.path.join(BASE_DIR, "Downloads"),
    os.path.join(BASE_DIR, "Downloads", "Video"),
]
target_base_path = os.path.join(BASE_DIR, "Videos", "Series", "K drama")

EPISODE_PATTERN = re.compile(
    r'(?:^|[-_. \[\(])(?:S(?P<season>\d+)\s*)?E(?:pisode|p)?\s*(?P<episode>\d+)(?![0-9a-zA-Z])',
    re.IGNORECASE,
)
HASH_SUBTITLE_PATTERN = re.compile(r'^subtitle_[0-9a-f]{8,}\.srt$', re.IGNORECASE)

MAX_CTIME_AFTER_SEC = 60.0    # SRT created up to 60s after MP4 download started
MAX_CTIME_BEFORE_SEC = 15.0   # SRT created up to 15s before MP4 download started
MIN_DURATION_GAP_SEC = -5.0   # Allow slight subtitle end overshoot
MAX_DURATION_GAP_SEC = 240.0  # Last subtitle within 4 min of MP4 end


def extract_kdrama_name(file_name):
    """
    Extracts a clean K-drama series title and folder name from file names.
    Examples:
      'Behind Your Touch [English]-S1E1-480P.mp4' -> 'Behind Your Touch'
      'Behind Your Touch [English]_S01E01_en.srt' -> 'Behind Your Touch'
      'Welcome to Waikiki-S2E1-480P.mp4'          -> 'Welcome to Waikiki S2'
      'Welcome to Waikiki S2_S02E01_en.srt'       -> 'Welcome to Waikiki S2'
    """
    base_name = os.path.splitext(file_name)[0]

    # Look for season and episode pattern
    # Matches patterns like -S1E1, _S02E01, -S2E1, -E01, .S01E01, etc.
    pattern = r'[-_. ]+(?:S(?P<season>\d+))?E(?:pisode|p)?\s*\d+'
    match = re.search(pattern, base_name, re.IGNORECASE)

    season_num = None
    if match:
        name = base_name[:match.start()]
        if match.group('season'):
            season_num = int(match.group('season'))
    else:
        # Fallback: cut before resolution/codec tags if present
        res_match = re.search(r'[-_. ]+(?:\d{3,4}p|HD|FHD|WEB-?DL)', base_name, re.IGNORECASE)
        if res_match:
            name = base_name[:res_match.start()]
        else:
            name = base_name

    # Remove bracketed language or release tags like [English], [Eng Sub], (K-Drama), etc.
    name = re.sub(r'\[.*?\]|\(.*?\)', '', name)

    # Clean up formatting
    name = name.replace("_", " ").strip()

    # Strip trailing S1 / Season 1 so Season 1 episodes stay in the base series folder
    if season_num == 1:
        name = re.sub(r'\s+(?:S0*1|Season\s*0*1)$', '', name, flags=re.IGNORECASE).strip()

    # If Season is 2 or higher (e.g. S2, S3), ensure the folder name includes the season
    if season_num and season_num > 1:
        # Check if the name already ends with S2, Season 2, or the season number
        if not re.search(rf'\b(?:S|Season\s*)?0*{season_num}\b$', name, re.IGNORECASE):
            name = f"{name} S{season_num}"

    return name


def extract_season_episode(file_name):
    """Return (season, episode) tuple from a filename, or None if not found."""
    match = EPISODE_PATTERN.search(os.path.splitext(file_name)[0])
    if not match:
        return None
    season = int(match.group("season")) if match.group("season") else 1
    episode = int(match.group("episode"))
    return (season, episode)


def _read_box_header(f, end_pos):
    """Read an MP4 box header starting at current file offset."""
    pos = f.tell()
    if pos + 8 > end_pos:
        return None
    header = f.read(8)
    if len(header) < 8:
        return None
    size, box_type = struct.unpack(">I4s", header)
    header_size = 8
    if size == 1:
        if pos + 16 > end_pos:
            return None
        ext = f.read(8)
        if len(ext) < 8:
            return None
        (size,) = struct.unpack(">Q", ext)
        header_size = 16
    elif size == 0:
        size = end_pos - pos
    if size < header_size or pos + size > end_pos:
        return None
    return pos, size, header_size, box_type


def get_mp4_duration(mp4_path):
    """Return MP4 duration in seconds using a pure-Python moov/mvhd box walker."""
    try:
        file_size = os.path.getsize(mp4_path)
        with open(mp4_path, "rb") as f:
            pos = 0
            while pos < file_size:
                f.seek(pos)
                box = _read_box_header(f, file_size)
                if box is None:
                    break
                box_pos, box_size, header_size, box_type = box
                if box_type == b"moov":
                    moov_end = box_pos + box_size
                    child_pos = box_pos + header_size
                    while child_pos < moov_end:
                        f.seek(child_pos)
                        child = _read_box_header(f, moov_end)
                        if child is None:
                            break
                        c_pos, c_size, c_hdr, c_type = child
                        if c_type == b"mvhd":
                            payload_size = c_size - c_hdr
                            payload = f.read(min(payload_size, 32))
                            if not payload:
                                return None
                            version = payload[0]
                            if version == 0 and len(payload) >= 20:
                                timescale, duration = struct.unpack(">II", payload[12:20])
                            elif version == 1 and len(payload) >= 32:
                                timescale, duration = struct.unpack(">IQ", payload[20:32])
                            else:
                                return None
                            return duration / timescale if timescale > 0 else None
                        child_pos = c_pos + c_size
                    return None
                pos = box_pos + box_size
    except OSError:
        return None
    return None


def get_srt_last_timestamp(srt_path):
    """Return the maximum subtitle timestamp in seconds, or None if unavailable."""
    try:
        with open(srt_path, "r", encoding="utf-8", errors="replace") as f:
            content = f.read()
    except OSError:
        return None

    matches = re.findall(r"(\d{1,2}):(\d{2}):(\d{2})[,.](\d{3})", content)
    if not matches:
        return None

    max_sec = None
    for h, m, s, ms in matches:
        total = int(h) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000.0
        if max_sec is None or total > max_sec:
            max_sec = total
    return max_sec


def match_hash_subtitles(source_list, target_base):
    """
    Pair hash-named subtitle files (subtitle_<hex>.srt) in source_list with
    unsubtitled .mp4 episodes under target_base using download creation time
    and duration validation, renaming them to <mp4_stem>.srt.

    Returns (moved_count, unmatched_count).
    """
    hash_srts = []
    cr_ctimes = []

    for src in source_list:
        if not os.path.exists(src):
            continue
        for file_name in sorted(os.listdir(src)):
            full_path = os.path.join(src, file_name)
            if not os.path.isfile(full_path):
                continue
            lower_name = file_name.lower()
            if lower_name.endswith((".crdownload", ".part", ".tmp")):
                try:
                    cr_ctimes.append(os.stat(full_path).st_ctime)
                except OSError:
                    pass
                continue
            if HASH_SUBTITLE_PATTERN.match(file_name):
                try:
                    ctime = os.stat(full_path).st_ctime
                except OSError:
                    continue
                hash_srts.append((full_path, ctime, get_srt_last_timestamp(full_path)))

    if not hash_srts:
        return 0, 0

    candidate_mp4s = []
    if os.path.exists(target_base):
        for entry in sorted(os.listdir(target_base)):
            if entry.lower().startswith("subtitle "):
                continue
            series_dir = os.path.join(target_base, entry)
            if not os.path.isdir(series_dir):
                continue
            dir_files = sorted(os.listdir(series_dir))
            srt_stems = set()
            srt_episodes = set()
            for fname in dir_files:
                if fname.lower().endswith(".srt"):
                    srt_stems.add(os.path.splitext(fname)[0].lower())
                    se = extract_season_episode(fname)
                    if se is not None:
                        srt_episodes.add(se)
            for fname in dir_files:
                if not fname.lower().endswith(".mp4"):
                    continue
                stem = os.path.splitext(fname)[0]
                if stem.lower() in srt_stems:
                    continue
                se = extract_season_episode(fname)
                if se is not None and se in srt_episodes:
                    continue
                mp4_path = os.path.join(series_dir, fname)
                if not os.path.isfile(mp4_path):
                    continue
                try:
                    mp4_ctime = os.stat(mp4_path).st_ctime
                except OSError:
                    continue
                candidate_mp4s.append((mp4_path, entry, mp4_ctime))

    duration_cache = {}
    scored_pairs = []

    for srt_path, srt_ctime, srt_last_ts in hash_srts:
        for mp4_path, series_folder, mp4_ctime in candidate_mp4s:
            diff = srt_ctime - mp4_ctime
            if not (-MAX_CTIME_BEFORE_SEC <= diff <= MAX_CTIME_AFTER_SEC):
                continue
            if any(abs(srt_ctime - cr_ctime) < abs(diff) for cr_ctime in cr_ctimes):
                continue

            if mp4_path not in duration_cache:
                duration_cache[mp4_path] = get_mp4_duration(mp4_path)
            mp4_duration = duration_cache[mp4_path]

            if mp4_duration is not None and srt_last_ts is not None:
                gap = mp4_duration - srt_last_ts
                if not (MIN_DURATION_GAP_SEC <= gap <= MAX_DURATION_GAP_SEC):
                    continue
                dur_penalty = abs(gap - 40.0)
            else:
                dur_penalty = 999.0

            score = (abs(diff) + (10.0 if diff < 0 else 0.0), dur_penalty)
            scored_pairs.append((score, srt_path, mp4_path, series_folder))

    scored_pairs.sort(key=lambda item: item[0])

    used_srts = set()
    used_mp4s = set()
    moved_count = 0

    for _score, srt_path, mp4_path, series_folder in scored_pairs:
        if srt_path in used_srts or mp4_path in used_mp4s:
            continue
        srt_name = os.path.basename(srt_path)
        new_srt_name = os.path.splitext(os.path.basename(mp4_path))[0] + ".srt"
        new_srt_path = os.path.join(os.path.dirname(mp4_path), new_srt_name)
        if os.path.exists(new_srt_path):
            continue
        try:
            shutil.move(srt_path, new_srt_path)
            print(f" -> Matched & Moved: {srt_name} -> {series_folder}\\{new_srt_name}")
            used_srts.add(srt_path)
            used_mp4s.add(mp4_path)
            moved_count += 1
        except Exception as e:
            print(f"[!] Error moving matched subtitle '{srt_name}': {e}")

    unmatched_count = len(hash_srts) - moved_count
    return moved_count, unmatched_count


def move():
    print("=" * 80)
    print(" K-DRAMA FILE MOVER (Automatic)")
    for src in source_paths:
        print(f" Source: {src}")
    print(f" Target Base: {target_base_path}")
    print("=" * 80)

    if not os.path.exists(target_base_path):
        os.makedirs(target_base_path, exist_ok=True)
        print(f"\nCreated base folder: '{target_base_path}'\n")

    moved_count = 0
    skipped_crdownload = 0

    for src in source_paths:
        if not os.path.exists(src):
            continue

        all_files = sorted(os.listdir(src))

        for file_name in all_files:
            old_path = os.path.join(src, file_name)
            if not os.path.isfile(old_path):
                continue

            # Ignore incomplete browser downloads (.crdownload, .part, .tmp)
            if file_name.lower().endswith((".crdownload", ".part", ".tmp")):
                skipped_crdownload += 1
                continue

            # Only process .mp4 and .srt files
            if not file_name.lower().endswith((".mp4", ".srt")):
                continue

            # Defer hash-named subtitles (subtitle_<hex>.srt) to Pass 2
            if HASH_SUBTITLE_PATTERN.match(file_name):
                continue

            # Check if this file has season/episode pattern indicating a series episode
            if not EPISODE_PATTERN.search(os.path.splitext(file_name)[0]):
                continue

            folder_title = extract_kdrama_name(file_name)
            if not folder_title:
                continue

            target_folder = os.path.join(target_base_path, folder_title)
            if not os.path.exists(target_folder):
                os.makedirs(target_folder, exist_ok=True)
                print(f"\n[+] Created folder: '{target_folder}'")

            new_path = os.path.join(target_folder, file_name)

            try:
                shutil.move(old_path, new_path)
                print(f" -> Moved: {file_name} -> {folder_title}\\")
                moved_count += 1
            except Exception as e:
                print(f"[!] Error moving '{file_name}': {e}")

    # Pass 2: Pair and move hash-named subtitle_<hex>.srt files
    hash_moved, hash_unmatched = match_hash_subtitles(source_paths, target_base_path)
    moved_count += hash_moved

    print("\n" + "=" * 80)
    print(f"Finished! Successfully moved {moved_count} file(s).")
    if skipped_crdownload > 0:
        print(f"Note: Skipped {skipped_crdownload} in-progress download (.crdownload) file(s).")
    if hash_unmatched > 0:
        print(f"Note: Left {hash_unmatched} unmatched subtitle_*.srt file(s) in Downloads.")
    print("=" * 80 + "\n")


if __name__ == "__main__":
    move()
