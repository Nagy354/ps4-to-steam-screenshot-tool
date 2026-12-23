"""
PS4-to-Steam Screenshot Tool - core conversion logic.

This module has no GUI dependencies (no tkinter import) so it can be
unit-tested headlessly and reused by any front end.

What changed vs. the old .bat-based tool, and why it was "broken":

1. Date parsing was fragile. The batch script grabbed only the text after
   the LAST underscore in the filename and blindly read characters 0-7 as
   YYYYMMDD. Any filename that didn't look exactly like
   "..._20220708155658.jpg" (extra suffixes, no underscore, a different
   PS4/USB-transfer naming scheme, etc.) silently produced garbage dates
   or fell back to "today". Here we scan the whole filename with a regex
   for a valid 14-digit (YYYYMMDDHHMMSS) or 8-digit (YYYYMMDD) run and
   validate month/day/hour/minute/second ranges before accepting it.

2. Hard external dependencies. The old tool required ImageMagick to be
   installed system-wide (with "add to PATH" checked) and shipped a
   separate exiftool.exe that had to sit next to the .bat file. Both are
   now replaced with pure-Python libraries (Pillow + piexif) that get
   bundled straight into the executable, so end users need nothing
   extra installed.

3. Filename collisions across runs. The old script always started its
   counter at 1, so running it twice for the same game on the same day
   silently overwrote the previous batch's screenshots (both files land
   on the same name). This version never overwrites: if a name is
   already taken it moves to the next free _2, _3, ... suffix.

Output names use Steam's own screenshot scheme, YYYYMMDDHHMMSS_N.jpg
(e.g. 20220708155658_1.jpg), the format Steam itself writes and the one
it reliably picks up after a restart. It also keeps the exact time.

4. No real error reporting. A failed `magick` or `exiftool` call just
   printed a generic line to a log file and moved on. Every step here
   can raise, and the caller gets a clear per-file success/failure list.
"""
from __future__ import annotations

import ctypes
import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable, Iterable, Optional

from PIL import Image
import piexif

SUPPORTED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".bmp"}
THUMBNAIL_BOX = (200, 112)
CONFIG_FILENAME = "ps4_to_steam_config.json"

# Tried in this order; the ones without a time get noon
_DATE_PATTERNS = [re.compile(p) for p in (
    r"(20\d{2})(\d{2})(\d{2})(\d{2})(\d{2})(\d{2})",                                       # 20220708155658 (PS4)
    r"(20\d{2})[-_.](\d{2})[-_.](\d{2})[-_. T]{1,3}(\d{2})[-_.:](\d{2})[-_.:](\d{2})",       # 2022-07-08 15-56-58
    r"(20\d{2})(\d{2})(\d{2})[-_ T](\d{2})(\d{2})(\d{2})(?!\d)",                            # 20220708_155658
    r"(20\d{2})(\d{2})(\d{2})",                                                            # 20220708
    r"(20\d{2})[-_.](\d{2})[-_.](\d{2})",                                                  # 2022-07-08
)]


# --------------------------------------------------------------------------
# Filename / date handling
# --------------------------------------------------------------------------

def extract_date_from_filename(filename: str, fallback: Optional[datetime] = None) -> datetime:
    """Find a plausible date/time embedded in a screenshot filename.

    A full date and time is tried first (what PS4 transfers embed), then a
    date alone. Digits that don't form a real calendar date are skipped
    rather than accepted blindly. Falls back to `fallback` (or now) if
    nothing valid is found anywhere in the name.
    """
    stem = Path(filename).stem
    for pattern in _DATE_PATTERNS:
        for start in range(len(stem)):
            match = pattern.match(stem, start)
            if not match:
                continue
            numbers = [int(g) for g in match.groups()]
            try:
                return datetime(*numbers) if len(numbers) == 6 else datetime(*numbers, 12)
            except ValueError:
                continue
    return fallback or datetime.now().replace(microsecond=0)


# --------------------------------------------------------------------------
# Image conversion
# --------------------------------------------------------------------------

def convert_to_jpeg(src_path: Path, dest_path: Path) -> None:
    """Give Steam a JPEG. One that already is a JPEG is copied as it is, so it loses nothing."""
    with Image.open(src_path) as img:
        img.load()                          # a damaged picture fails here, before anything is written
        if img.format == "JPEG" and img.mode in ("RGB", "L"):
            shutil.copyfile(src_path, dest_path)
            return
        if img.mode not in ("RGB", "L"):
            img = img.convert("RGB")
        img.save(dest_path, "JPEG", quality=95)


def make_thumbnail(full_size_path: Path, thumb_path: Path, box=THUMBNAIL_BOX) -> None:
    """Create the thumbnail Steam's uploader expects: exactly 200px wide,
    height scaled to keep the aspect ratio (200x112 for 16:9 screenshots).

    Image.thumbnail() rounds down and gave 199x112 for 1920x1080, so the
    size is computed explicitly here.
    """
    width = box[0]
    with Image.open(full_size_path) as img:
        height = max(1, round(img.height * width / img.width))
        thumb = img.resize((width, height), Image.LANCZOS)
        thumb.save(thumb_path, "JPEG", quality=90)


def set_exif_date(jpeg_path: Path, dt: datetime) -> None:
    """Write Date Taken / DateTimeOriginal / DateTimeDigitized EXIF tags."""
    date_str = dt.strftime("%Y:%m:%d %H:%M:%S")
    try:
        exif_dict = piexif.load(str(jpeg_path))
    except Exception:
        exif_dict = {"0th": {}, "Exif": {}, "GPS": {}, "1st": {}, "thumbnail": None}

    exif_dict.setdefault("0th", {})[piexif.ImageIFD.DateTime] = date_str
    exif_dict.setdefault("Exif", {})[piexif.ExifIFD.DateTimeOriginal] = date_str
    exif_dict.setdefault("Exif", {})[piexif.ExifIFD.DateTimeDigitized] = date_str
    # A malformed / absent thumbnail entry makes piexif.dump raise on some files.
    exif_dict["thumbnail"] = None

    exif_bytes = piexif.dump(exif_dict)
    piexif.insert(exif_bytes, str(jpeg_path))


# --------------------------------------------------------------------------
# Filesystem timestamps (Date Created / Date Modified)
# --------------------------------------------------------------------------

def set_filesystem_dates(path: Path, dt: datetime) -> None:
    """Set modified/accessed time everywhere, and creation time on Windows."""
    ts = dt.timestamp()
    os.utime(path, (ts, ts))
    if sys.platform == "win32":
        _set_windows_creation_time(path, dt)


def _set_windows_creation_time(path: Path, dt: datetime) -> None:  # pragma: no cover - Windows only
    from ctypes import wintypes

    GENERIC_WRITE = 0x40000000
    FILE_SHARE_READ = 0x00000001
    FILE_SHARE_WRITE = 0x00000002
    OPEN_EXISTING = 3
    FILE_ATTRIBUTE_NORMAL = 0x80
    EPOCH_AS_FILETIME = 116444736000000000
    HUNDREDS_OF_NS = 10_000_000

    kernel32 = ctypes.windll.kernel32
    kernel32.CreateFileW.restype = wintypes.HANDLE
    kernel32.CreateFileW.argtypes = [
        wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
        wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE,
    ]
    kernel32.SetFileTime.argtypes = [
        wintypes.HANDLE,
        ctypes.POINTER(wintypes.FILETIME),
        ctypes.POINTER(wintypes.FILETIME),
        ctypes.POINTER(wintypes.FILETIME),
    ]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]

    filetime_int = int(dt.timestamp() * HUNDREDS_OF_NS) + EPOCH_AS_FILETIME
    filetime = wintypes.FILETIME(filetime_int & 0xFFFFFFFF, filetime_int >> 32)

    handle = kernel32.CreateFileW(
        str(path), GENERIC_WRITE, FILE_SHARE_READ | FILE_SHARE_WRITE, None,
        OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, None,
    )
    if handle in (None, wintypes.HANDLE(-1).value):     # couldn't open it
        return
    try:
        kernel32.SetFileTime(handle, ctypes.byref(filetime), None, ctypes.byref(filetime))
    finally:
        kernel32.CloseHandle(handle)


# --------------------------------------------------------------------------
# Steam helpers
# --------------------------------------------------------------------------

def detect_steam_path() -> Optional[Path]:
    """Look up Steam's install directory from the Windows registry."""
    if sys.platform != "win32":
        return None
    try:
        import winreg
    except ImportError:  # pragma: no cover
        return None

    candidates = [
        (winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamPath"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Valve\Steam", "InstallPath"),
    ]
    for hive, subkey, value_name in candidates:
        try:
            with winreg.OpenKey(hive, subkey) as key:
                value, _ = winreg.QueryValueEx(key, value_name)
                path = Path(value)
                if path.exists():
                    return path
        except (FileNotFoundError, OSError):
            continue
    return None


def list_userdata_ids(steam_path: Path) -> list[str]:
    """Return the numeric SteamID3 folders under <steam>/userdata."""
    userdata = Path(steam_path) / "userdata"
    if not userdata.is_dir():
        return []
    ids = [p.name for p in userdata.iterdir() if p.is_dir() and p.name.isdigit() and p.name != "0"]    # 0 isn't an account
    # Most-recently-used account first, since that's usually the one wanted.
    ids.sort(key=lambda i: (userdata / i).stat().st_mtime, reverse=True)
    return ids


def kill_steam() -> None:
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/F", "/IM", "steam.exe"], capture_output=True)


def launch_steam(steam_path: Path) -> None:
    exe = Path(steam_path) / "steam.exe"
    if sys.platform == "win32" and exe.exists():
        subprocess.Popen([str(exe)])


def open_in_file_explorer(path: Path) -> None:
    if sys.platform == "win32":
        os.startfile(path)  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.run(["open", str(path)])
    else:
        subprocess.run(["xdg-open", str(path)])


# --------------------------------------------------------------------------
# Config persistence (remembers Steam path / user id / last app id)
# --------------------------------------------------------------------------

def app_dir() -> Path:
    """Directory the exe/script lives in (works both frozen and as .py)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent


def load_config() -> dict:
    path = app_dir() / CONFIG_FILENAME
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return {}
    return {}


def save_config(cfg: dict) -> None:
    path = app_dir() / CONFIG_FILENAME
    try:
        path.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    except OSError:
        pass


# --------------------------------------------------------------------------
# Main conversion pipeline
# --------------------------------------------------------------------------

@dataclass
class ConversionResult:
    source: Path
    output: Optional[Path]
    ok: bool
    error: Optional[str] = None


def steam_filename(dt: datetime, screenshots_dir: Path) -> str:
    """Steam's native name, YYYYMMDDHHMMSS_N.jpg, using the first N that
    isn't taken yet so existing screenshots are never overwritten."""
    stamp = dt.strftime("%Y%m%d%H%M%S")
    n = 1
    while (screenshots_dir / f"{stamp}_{n}.jpg").exists():
        n += 1
    return f"{stamp}_{n}.jpg"


def build_screenshots_dir(steam_path: Path, user_id: str, app_id: str) -> Path:
    return Path(steam_path) / "userdata" / str(user_id) / "760" / "remote" / str(app_id) / "screenshots"


def process_folder(
    source_folder: Path,
    steam_path: Path,
    user_id: str,
    app_id: str,
    log: Callable[[str], None] = print,
    progress: Optional[Callable[[int, int], None]] = None,
) -> list[ConversionResult]:
    """Convert every supported image in `source_folder` into Steam's
    screenshot format under the given Steam userdata/app folder.
    Returns one ConversionResult per source file.
    """
    source_folder = Path(source_folder)
    screenshots_dir = build_screenshots_dir(steam_path, user_id, app_id)
    thumbnails_dir = screenshots_dir / "thumbnails"
    screenshots_dir.mkdir(parents=True, exist_ok=True)
    thumbnails_dir.mkdir(parents=True, exist_ok=True)

    files = sorted(
        p for p in source_folder.iterdir()
        if p.is_file() and p.suffix.lower() in SUPPORTED_EXTENSIONS
    )
    if not files:
        log("[WARNING] No supported image files (.jpg, .jpeg, .png, .bmp) found in that folder.")
        return []

    results: list[ConversionResult] = []
    total = len(files)
    for i, src in enumerate(files, start=1):
        made: list[Path] = []
        try:
            dt = extract_date_from_filename(src.name)
            new_name = steam_filename(dt, screenshots_dir)
            date_str = dt.strftime("%Y-%m-%d %H:%M:%S")

            full_path = screenshots_dir / new_name
            thumb_path = thumbnails_dir / new_name
            made = [full_path, thumb_path]

            convert_to_jpeg(src, full_path)
            make_thumbnail(full_path, thumb_path)
            set_exif_date(full_path, dt)
            set_exif_date(thumb_path, dt)
            set_filesystem_dates(full_path, dt)
            set_filesystem_dates(thumb_path, dt)

            log(f"[OK] {src.name} -> {new_name}  (date: {date_str})")
            results.append(ConversionResult(src, full_path, True))
        except Exception as exc:  # noqa: BLE001 - surface every failure to the user
            for half_done in made:
                half_done.unlink(missing_ok=True)
            log(f"[ERROR] {src.name}: {exc}")
            results.append(ConversionResult(src, None, False, str(exc)))
        if progress:
            progress(i, total)

    return results
