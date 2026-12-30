import os
import shutil
import re

BASE_DIR = os.environ.get("MEDIA_BASE_DIR", os.path.expanduser("~"))
source_paths = [
    os.path.join(BASE_DIR, "Downloads"),
    os.path.join(BASE_DIR, "Downloads", "Video"),
]
target_base_path = os.path.join(BASE_DIR, "Videos", "Tech")

VIDEO_EXTENSIONS = (".mp4", ".mkv", ".webm", ".mov", ".avi", ".srt", ".vtt")
INCOMPLETE_EXTENSIONS = (".crdownload", ".part", ".tmp")

# Case-insensitive patterns that strongly indicate a tech/programming video
TECH_KEYWORDS = [
    # Languages & runtimes
    r"\bpython\b", r"\bjava\b", r"\bjavascript\b", r"\btypescript\b",
    r"\bc\+\+\b", r"\bcsharp\b", r"\bgolang\b", r"\brust\b", r"\bkotlin\b",
    r"\bsql\b", r"\bhtml\b", r"\bcss\b", r"\bbash\b", r"\bpowershell\b",
    # Frameworks & libraries
    r"\bspring\s*boot\b", r"\bspring\s*framework\b", r"\bflask\b", r"\bdjango\b",
    r"\breact\b", r"\bangular\b", r"\bvue\b", r"\bnext\.?js\b", r"\bnode\.?js\b",
    r"\bkivy\b", r"\bpyqt\b", r"\bpyside\b", r"\bfastapi\b", r"\bexpress\b",
    # Tools, DevOps, Cloud & Concepts
    r"\bmaven\b", r"\bgradle\b", r"\bgitlab\b", r"\bgithub\b", r"\bgit\b",
    r"\bci\s*/?\s*cd\b", r"\bdocker\b", r"\bkubernetes\b", r"\bk8s\b",
    r"\baws\b", r"\bazure\b", r"\bgcp\b", r"\blinux\b", r"\bdevops\b",
    r"\brest\s*api\b", r"\bgraphql\b", r"\bmicroservices\b",
    r"\bdependency\s+injection\b", r"\bioc\b", r"\bloose\s+coupling\b",
    r"\bdata\s+structures?\b", r"\balgorithms?\b", r"\bmachine\s+learning\b",
    r"\bdeep\s+learning\b", r"\bsystem\s+design\b", r"\bdatabase\b",
    # Course / tutorial markers
    r"\bfull\s+course\b", r"\bcrash\s+course\b", r"\btutorial\s+for\s+beginners\b",
    r"\bprogramming\b", r"\bcoding\b", r"\bsoftware\s+engineering\b",
]

TECH_PATTERN = re.compile("|".join(TECH_KEYWORDS), re.IGNORECASE)
SERIES_PATTERN = re.compile(r"(?:^AnimePahe_|[-_. ]+(?:S\d+)?E(?:pisode|p)?\s*\d+)", re.IGNORECASE)


def is_tech_video(file_name):
    """Return True if the file looks like a tech/programming video."""
    lower_name = file_name.lower()
    if lower_name.endswith(INCOMPLETE_EXTENSIONS):
        return False
    if not lower_name.endswith(VIDEO_EXTENSIONS):
        return False

    # Exclude anime/K-drama series episodes
    if SERIES_PATTERN.search(file_name):
        return False

    return bool(TECH_PATTERN.search(file_name))


def move():
    print("=" * 80)
    print(" TECH VIDEO MOVER (Automatic)")
    for src in source_paths:
        print(f" Source: {src}")
    print(f" Target Base: {target_base_path}")
    print("=" * 80)

    if not os.path.exists(target_base_path):
        os.makedirs(target_base_path, exist_ok=True)
        print(f"\nCreated base folder: '{target_base_path}'\n")

    moved_count = 0
    skipped_crdownload = 0
    skipped_existing = 0

    for src in source_paths:
        if not os.path.exists(src):
            continue

        for file_name in sorted(os.listdir(src)):
            old_path = os.path.join(src, file_name)
            if not os.path.isfile(old_path):
                continue

            if file_name.lower().endswith(INCOMPLETE_EXTENSIONS):
                skipped_crdownload += 1
                continue

            if not is_tech_video(file_name):
                continue

            new_path = os.path.join(target_base_path, file_name)
            if os.path.exists(new_path):
                print(f" [~] Skipped (already exists): {file_name}")
                skipped_existing += 1
                continue

            try:
                shutil.move(old_path, new_path)
                print(f" -> Moved: {file_name}")
                moved_count += 1
            except Exception as e:
                print(f" [!] Error moving '{file_name}': {e}")

    print("\n" + "=" * 80)
    print(f"Finished! Successfully moved {moved_count} tech video(s).")
    if skipped_existing > 0:
        print(f"Note: Skipped {skipped_existing} file(s) that already exist in target.")
    if skipped_crdownload > 0:
        print(f"Note: Skipped {skipped_crdownload} in-progress download file(s).")
    print("=" * 80 + "\n")


if __name__ == "__main__":
    move()
