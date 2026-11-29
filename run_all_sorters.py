import contextlib
import datetime
import os
import traceback

import anime_script
import kdrama_script
import tech_script

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
LOG_PATH = os.path.join(BASE_DIR, "sorter.log")
MAX_LOG_BYTES = 1024 * 1024  # 1 MB


def trim_log_if_large():
    try:
        if os.path.exists(LOG_PATH) and os.path.getsize(LOG_PATH) > MAX_LOG_BYTES:
            with open(LOG_PATH, "r", encoding="utf-8", errors="replace") as f:
                lines = f.readlines()[-500:]
            with open(LOG_PATH, "w", encoding="utf-8") as f:
                f.writelines(lines)
    except Exception:
        pass


def main():
    trim_log_if_large()
    timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with open(LOG_PATH, "a", encoding="utf-8", errors="replace") as log_file:
        log_file.write(f"\n[{timestamp}] === Auto-Sorter Run Started ===\n")
        with contextlib.redirect_stdout(log_file), contextlib.redirect_stderr(log_file):
            for name, fn in [
                ("anime_script", anime_script.move),
                ("kdrama_script", kdrama_script.move),
                ("tech_script", tech_script.move),
            ]:
                try:
                    fn()
                except Exception:
                    print(f"[ERROR] {name} failed:")
                    traceback.print_exc()


if __name__ == "__main__":
    main()
