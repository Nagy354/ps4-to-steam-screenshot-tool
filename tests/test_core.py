"""Manual smoke tests for ps4_to_steam_core.py (run headlessly, no GUI)."""
import shutil
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
import ps4_to_steam_core as core
from PIL import Image
import piexif

TMP = Path("/tmp/ps4_test")
if TMP.exists():
    shutil.rmtree(TMP)
TMP.mkdir(parents=True)

SOURCE = TMP / "source"
SOURCE.mkdir()
STEAM = TMP / "Steam"
USER_ID = "12345678"
APP_ID = "268910"

failures = []


def check(label, cond):
    status = "PASS" if cond else "FAIL"
    print(f"[{status}] {label}")
    if not cond:
        failures.append(label)


# ---------------------------------------------------------------- date parsing
cases = {
    "Screenshot_20220708155658.jpg": datetime(2022, 7, 8, 15, 56, 58),
    "Screenshot_20220708155658_1.jpg": datetime(2022, 7, 8, 15, 56, 58),  # old tool broke on this
    "IMG-20220708-WA0001.jpg": datetime(2022, 7, 8, 12, 0, 0),
    "20200101190533.jpg": datetime(2020, 1, 1, 19, 5, 33),
    "Bloodborne\u2122_20211119213012.jpg": datetime(2021, 11, 19, 21, 30, 12),
    "FIFA 2021_20211119213012.jpg": datetime(2021, 11, 19, 21, 30, 12),          # the year in the title isn't the date
    "Game Screenshot 2022.07.08 - 15.56.58.01.png": datetime(2022, 7, 8, 15, 56, 58),
    "2022-07-08_15-56-58.png": datetime(2022, 7, 8, 15, 56, 58),
    "20220708_155658.jpg": datetime(2022, 7, 8, 15, 56, 58),
    "shot 2022-07-08.png": datetime(2022, 7, 8, 12, 0, 0),
    "Level 20991399.jpg": None,                                                 # digits, but not a date
    "vacation photo.jpg": None,  # no date -> fallback used, just check it doesn't crash
}
for name, expected in cases.items():
    dt = core.extract_date_from_filename(name)
    if expected is not None:
        check(f"date parse '{name}' -> {dt}", dt == expected)
    else:
        check(f"date parse '{name}' falls back without crashing -> {dt}", isinstance(dt, datetime))

# ---------------------------------------------------------------- build fake screenshots
filenames = [
    "Screenshot_20220708155658.jpg",
    "Screenshot_20220709090000_1.jpg",
    "Screenshot_20220709090000_2.jpg",  # same second as previous -> needs a _2 suffix
    "random_shot.png",  # no parseable date -> should still process, using fallback date
]
for i, name in enumerate(filenames):
    img = Image.new("RGB", (1920, 1080), color=(10 * i, 20, 30))
    img.save(SOURCE / name)

# ---------------------------------------------------------------- run conversion
log_lines = []
results = core.process_folder(
    source_folder=SOURCE,
    steam_path=STEAM,
    user_id=USER_ID,
    app_id=APP_ID,
    log=log_lines.append,
)
for line in log_lines:
    print("   ", line)

check("all 4 files processed", len(results) == 4)
check("all succeeded", all(r.ok for r in results))

screenshots_dir = core.build_screenshots_dir(STEAM, USER_ID, APP_ID)
thumbs_dir = screenshots_dir / "thumbnails"
out_files = sorted(p.name for p in screenshots_dir.glob("*.jpg"))
thumb_files = sorted(p.name for p in thumbs_dir.glob("*.jpg"))

check(f"4 full-size files created: {out_files}", len(out_files) == 4)
check(f"4 thumbnails created: {thumb_files}", len(thumb_files) == 4)
check("filenames match Steam format YYYYMMDDHHMMSS_N.jpg", all(
    __import__("re").fullmatch(r"\d{14}_\d+\.jpg", n) for n in out_files
))

# two screenshots share the same second -> _1 and _2
same_sec = sorted(n for n in out_files if n.startswith("20220709090000"))
check(f"same-second files got _1 and _2: {same_sec}", same_sec == ["20220709090000_1.jpg", "20220709090000_2.jpg"])

# a JPEG keeps every pixel: it's copied, not compressed a second time
with Image.open(SOURCE / "Screenshot_20220708155658.jpg") as before, Image.open(screenshots_dir / "20220708155658_1.jpg") as after:
    check("a JPEG screenshot keeps its exact pixels", before.tobytes() == after.tobytes())

# thumbnail size check
sample_thumb = next(thumbs_dir.glob("*.jpg"))
with Image.open(sample_thumb) as im:
    check(f"thumbnail is exactly 200x112 for a 16:9 screenshot (got {im.size})", im.size == (200, 112))

# EXIF check
sample_full = screenshots_dir / "20220708155658_1.jpg"
check(f"expected filename for known date exists: {sample_full.name}", sample_full.exists())
exif = piexif.load(str(sample_full))
dt_original = exif["Exif"].get(piexif.ExifIFD.DateTimeOriginal, b"").decode()
check(f"EXIF DateTimeOriginal set correctly (got {dt_original})", dt_original == "2022:07:08 15:56:58")

# filesystem mtime check
import os
mtime = os.path.getmtime(sample_full)
expected_ts = datetime(2022, 7, 8, 15, 56, 58).timestamp()
check("filesystem mtime matches parsed date", abs(mtime - expected_ts) < 2)

# ---------------------------------------------------------------- re-run: no overwrite
results2 = core.process_folder(
    source_folder=SOURCE,
    steam_path=STEAM,
    user_id=USER_ID,
    app_id=APP_ID,
    log=print,
)
out_files_after = sorted(p.name for p in screenshots_dir.glob("*.jpg"))
check(
    f"second run adds new files instead of overwriting (before={len(out_files)}, after={len(out_files_after)})",
    len(out_files_after) == len(out_files) + 4,
)

# ---------------------------------------------------------------- damaged picture
damaged = TMP / "damaged"
damaged.mkdir()
good = (SOURCE / "Screenshot_20220708155658.jpg").read_bytes()
(damaged / "Broken_20230101101010.jpg").write_bytes(good[: len(good) // 2])
(damaged / "Fine_20230101101011.png").write_bytes((SOURCE / "random_shot.png").read_bytes())
mixed = core.process_folder(damaged, STEAM, USER_ID, "111", log=print)
check("a damaged picture is reported and the next one still works", [r.ok for r in mixed] == [False, True])
left = sorted(p.name for p in core.build_screenshots_dir(STEAM, USER_ID, "111").rglob("*.jpg"))
check(f"and it leaves nothing behind in Steam's folder: {left}", left == ["20230101101011_1.jpg"] * 2)

# ---------------------------------------------------------------- user list
(STEAM / "userdata" / "0").mkdir(parents=True, exist_ok=True)
check("the 0 folder isn't offered as an account", core.list_userdata_ids(STEAM) == [USER_ID])

# ---------------------------------------------------------------- empty folder warning
empty_dir = TMP / "empty"
empty_dir.mkdir()
warn_log = []
empty_results = core.process_folder(empty_dir, STEAM, USER_ID, "999999", log=warn_log.append)
check("empty folder returns no results", empty_results == [])
check("empty folder logs a warning", any("WARNING" in l for l in warn_log))

print()
if failures:
    print(f"{len(failures)} CHECK(S) FAILED:")
    for f in failures:
        print(" -", f)
    sys.exit(1)
else:
    print("ALL CHECKS PASSED")
