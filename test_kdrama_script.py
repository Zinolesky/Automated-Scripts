import os
import struct
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import kdrama_script


def _box(box_type, payload, use_extended_size=False):
    if use_extended_size:
        return struct.pack(">I4sQ", 1, box_type, 16 + len(payload)) + payload
    return struct.pack(">I4s", 8 + len(payload), box_type) + payload


def _build_synthetic_mp4(path, timescale, duration_units, version=0):
    if version == 0:
        # version(1) + flags(3) + ctime(4) + mtime(4) + timescale(4) + duration(4) + rest
        mvhd_payload = struct.pack(">B3sIIII", 0, b"\x00\x00\x00", 0, 0, timescale, duration_units) + b"\x00" * 80
    else:
        # version(1) + flags(3) + ctime(8) + mtime(8) + timescale(4) + duration(8) + rest
        mvhd_payload = struct.pack(">B3sQQIQ", 1, b"\x00\x00\x00", 0, 0, timescale, duration_units) + b"\x00" * 80

    ftyp = _box(b"ftyp", b"isom\x00\x00\x02\x00isom")
    mdat = _box(b"mdat", b"\x00" * 64)
    moov = _box(b"moov", _box(b"mvhd", mvhd_payload))
    with open(path, "wb") as f:
        f.write(ftyp + mdat + moov)


def _write_srt(path, last_timestamp):
    with open(path, "w", encoding="utf-8") as f:
        f.write(f"1\n00:00:01,000 --> 00:00:03,000\nHello\n\n2\n00:00:04,000 --> {last_timestamp}\nBye\n")


class TestKdramaScript(unittest.TestCase):
    def test_extract_kdrama_name(self):
        cases = [
            ("Work Later, Drink Now S1_S01E01_en.srt", "Work Later, Drink Now"),
            ("Work Later, Drink Now-S1E1-720P.mp4", "Work Later, Drink Now"),
            ("Work Later, Drink Now Season 1_S01E02_en.srt", "Work Later, Drink Now"),
            ("Welcome to Waikiki S2_S02E01_en.srt", "Welcome to Waikiki S2"),
            ("Welcome to Waikiki-S2E1-480P.mp4", "Welcome to Waikiki S2"),
            ("Weak Hero Class 1-S1E1-720P.mp4", "Weak Hero Class 1"),
        ]
        for filename, expected in cases:
            with self.subTest(filename=filename):
                self.assertEqual(kdrama_script.extract_kdrama_name(filename), expected)

    def test_patterns_reject_hashes_and_match_episodes(self):
        hash_files = [
            "subtitle_5b5110517e610b953ed7853d87dfb0e4.srt",
            "subtitle_9236e881aee3076af64c138c7fb4c92e.srt",
            "subtitle_beb95f926e17db6f92a13f1655e9f275.srt",
        ]
        for fname in hash_files:
            with self.subTest(hash_file=fname):
                stem = os.path.splitext(fname)[0]
                self.assertIsNone(kdrama_script.EPISODE_PATTERN.search(stem))
                self.assertIsNotNone(kdrama_script.HASH_SUBTITLE_PATTERN.match(fname))

        episode_files = [
            ("Work Later, Drink Now-S1E1-720P.mp4", (1, 1)),
            ("Work Later, Drink Now S1_S01E01_en.srt", (1, 1)),
            ("Welcome to Waikiki-S2E12-480P.mp4", (2, 12)),
            ("My Show - E05.mp4", (1, 5)),
        ]
        for fname, expected_se in episode_files:
            with self.subTest(episode_file=fname):
                stem = os.path.splitext(fname)[0]
                self.assertIsNotNone(kdrama_script.EPISODE_PATTERN.search(stem))
                self.assertEqual(kdrama_script.extract_season_episode(fname), expected_se)
                self.assertIsNone(kdrama_script.HASH_SUBTITLE_PATTERN.match(fname))

    def test_get_mp4_duration_v0_v1_and_invalid(self):
        with tempfile.TemporaryDirectory() as tmp:
            v0_path = os.path.join(tmp, "v0.mp4")
            _build_synthetic_mp4(v0_path, timescale=1000, duration_units=1285000, version=0)
            self.assertAlmostEqual(kdrama_script.get_mp4_duration(v0_path), 1285.0, places=3)

            v1_path = os.path.join(tmp, "v1.mp4")
            _build_synthetic_mp4(v1_path, timescale=1000, duration_units=2767400, version=1)
            self.assertAlmostEqual(kdrama_script.get_mp4_duration(v1_path), 2767.4, places=3)

            empty_path = os.path.join(tmp, "empty.mp4")
            open(empty_path, "wb").close()
            self.assertIsNone(kdrama_script.get_mp4_duration(empty_path))

            bad_path = os.path.join(tmp, "bad.mp4")
            with open(bad_path, "wb") as f:
                f.write(b"\x00\x00\x00\x04ftypinvalid")
            self.assertIsNone(kdrama_script.get_mp4_duration(bad_path))

    def test_get_srt_last_timestamp(self):
        with tempfile.TemporaryDirectory() as tmp:
            srt_path = os.path.join(tmp, "sub.srt")
            _write_srt(srt_path, "00:35:37,050")
            self.assertAlmostEqual(kdrama_script.get_srt_last_timestamp(srt_path), 2137.05, places=3)

            empty_srt = os.path.join(tmp, "empty.srt")
            with open(empty_srt, "w", encoding="utf-8") as f:
                f.write("no timestamps here\n")
            self.assertIsNone(kdrama_script.get_srt_last_timestamp(empty_srt))

    def test_match_hash_subtitles(self):
        with tempfile.TemporaryDirectory() as tmp:
            downloads = os.path.join(tmp, "Downloads")
            k_drama = os.path.join(tmp, "K drama")
            series_dir = os.path.join(k_drama, "Work Later, Drink Now")
            os.makedirs(downloads)
            os.makedirs(series_dir)

            # Covered MP4s (by stem.srt and by _S01E01_en.srt)
            ep1_mp4 = os.path.join(series_dir, "Work Later, Drink Now-S1E1-720P.mp4")
            ep1_srt = os.path.join(series_dir, "Work Later, Drink Now S1_S01E01_en.srt")
            ep2_mp4 = os.path.join(series_dir, "Work Later, Drink Now-S1E2-720P.mp4")
            ep2_srt = os.path.join(series_dir, "Work Later, Drink Now-S1E2-720P.srt")
            _build_synthetic_mp4(ep1_mp4, 1000, 1620000)
            _write_srt(ep1_srt, "00:26:30,000")
            _build_synthetic_mp4(ep2_mp4, 1000, 1500000)
            _write_srt(ep2_srt, "00:24:30,000")

            # Unsubtitled MP4s to be matched
            ep3_mp4 = os.path.join(series_dir, "Work Later, Drink Now-S1E3-480P.mp4")
            ep5_mp4 = os.path.join(series_dir, "Work Later, Drink Now-S1E5-480P.mp4")
            _build_synthetic_mp4(ep3_mp4, 1000, 1285000)  # 21:25
            _build_synthetic_mp4(ep5_mp4, 1000, 1830000)  # 30:30

            # In-progress download file
            cr_file = os.path.join(downloads, "Work Later, Drink Now-S1E9-720P.mp4.crdownload")
            open(cr_file, "wb").close()

            # Hash subtitles in Downloads
            srt_ep3 = os.path.join(downloads, "subtitle_24b6d2bd093504dceef94441d4965fb7.srt")
            srt_ep5 = os.path.join(downloads, "subtitle_509c66059891b194f4218bb023b5116b.srt")
            srt_too_long = os.path.join(downloads, "subtitle_5b5110517e610b953ed7853d87dfb0e4.srt")
            srt_for_cr = os.path.join(downloads, "subtitle_9236e881aee3076af64c138c7fb4c92e.srt")
            srt_old = os.path.join(downloads, "subtitle_aaaaaaaa11111111bbbbbbbb22222222.srt")

            _write_srt(srt_ep3, "00:20:49,000")       # 1249s -> matches E3 (1285s)
            _write_srt(srt_ep5, "00:29:54,000")       # 1794s -> matches E5 (1830s)
            _write_srt(srt_too_long, "00:35:00,000")  # 2100s -> exceeds E3/E5 duration
            _write_srt(srt_for_cr, "00:29:50,000")    # closer to .crdownload than E5
            _write_srt(srt_old, "00:20:40,000")       # outside ctime window

            ctimes = {
                ep1_mp4: 1000.0,
                ep2_mp4: 1050.0,
                ep3_mp4: 2000.0,
                srt_ep3: 2004.0,
                srt_too_long: 2012.0,
                srt_old: 2500.0,
                ep5_mp4: 3000.0,
                srt_ep5: 3003.0,
                cr_file: 3008.0,
                srt_for_cr: 3009.0,
            }

            real_stat = os.stat

            def fake_stat(path):
                st = real_stat(path)
                if path in ctimes:
                    return SimpleNamespace(st_ctime=ctimes[path], st_size=st.st_size, st_mode=st.st_mode)
                return st

            with patch("kdrama_script.os.stat", side_effect=fake_stat):
                moved, unmatched = kdrama_script.match_hash_subtitles([downloads], k_drama)

            self.assertEqual(moved, 2)
            self.assertEqual(unmatched, 3)

            self.assertTrue(os.path.exists(os.path.join(series_dir, "Work Later, Drink Now-S1E3-480P.srt")))
            self.assertTrue(os.path.exists(os.path.join(series_dir, "Work Later, Drink Now-S1E5-480P.srt")))
            self.assertFalse(os.path.exists(srt_ep3))
            self.assertFalse(os.path.exists(srt_ep5))

            self.assertTrue(os.path.exists(srt_too_long))
            self.assertTrue(os.path.exists(srt_for_cr))
            self.assertTrue(os.path.exists(srt_old))


if __name__ == "__main__":
    unittest.main()
