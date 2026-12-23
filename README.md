# <img src="assets/logo.png" width="40" align="top" alt=""> PS4-to-Steam Screenshot Tool

*Built in July 2025 as a batch script, rewritten as a Python app in August 2026*

A tool to convert screenshots from your PS4 into the format Steam's
screenshot uploader expects, while preserving the original "Date Taken."

It renames files to Steam's own `YYYYMMDDHHMMSS_N.jpg` scheme (e.g.
`20220708155658_1.jpg`), generates the
200x112 thumbnail Steam requires, and sets the file's Date Created /
Date Modified and EXIF "Date Taken" to match the date embedded in the
original PS4 filename. JPG screenshots are copied as they are, so they
lose no quality; PNG and BMP files are converted.

![The window shows the screenshots as a strip of film, with the date it found burnt into each picture in orange digits](assets/screenshot.png)

---

## What changed

This used to be a `.bat` script that shelled out to a separately
installed copy of ImageMagick and a bundled `exiftool.exe`. It's been
rewritten as a small Python app with a proper window (folder pickers,
a progress bar, a log) instead of a black console window you drag
folders onto. The old bugs that made it unreliable are fixed:

- **Date parsing was fragile.** The batch script only looked at the text
  after the *last* underscore in a filename and assumed the first 8
  characters were `YYYYMMDD`. Anything that didn't match that exact
  shape (an extra suffix like `_1`, no underscore, a different naming
  scheme) silently produced a wrong date or fell back to "today." The
  new version scans the whole filename for a valid embedded date/time
  and validates it before using it.
- **It required installing ImageMagick separately** (with a "add to
  PATH" checkbox that's easy to miss) and shipping a raw `exiftool.exe`
  next to the script. Both are gone - image conversion and EXIF writing
  are now done with bundled Python libraries, so the portable `.exe`
  needs nothing else installed.
- **Re-running it for the same game/day overwrote your previous
  import.** The counter always started at 1, so converting a second
  batch of screenshots for a game you'd already added screenshots to
  could silently replace the earlier files. It now never overwrites:
  a name that's already taken gets the next `_2`, `_3`, ... suffix.
- **Failures were easy to miss.** Everything now gets reported per-file
  in the on-screen log instead of a separate log file you had to go
  find.

---

## Using it

1. **Get `PS4ToSteamTool.exe`** - either download it from the
   [Releases page](https://github.com/Nagy354/ps4-to-steam-screenshot-tool/releases)
   (use v1.1.0 or newer), or build it yourself in about a minute (see below).
2. **Copy your PS4 screenshots** into a single folder on your PC. Keep
   the original filenames - the tool reads the date from them (works
   with the standard PS4 transfer names like
   `Screenshot_20220708155658.jpg`, and with most other date-stamped
   naming schemes too).
3. **Run `PS4ToSteamTool.exe`.**
   - Point it at your Steam install folder (it tries to auto-detect
     this).
   - Pick your Steam UserData ID from the dropdown (click Refresh
     after setting the Steam folder if it's empty).
   - Enter the game's Steam App ID - it's the number in the store URL,
     e.g. Cuphead's `store.steampowered.com/app/268910/` -> `268910`.
   - Browse to the folder of screenshots from step 2. The first few show
     up on a strip of film, with the date found in their name stamped on the
     picture like an old camera did. Dashes instead of a date mean that file
     will get today's date.
4. **Click Convert.** By default it closes Steam first (Steam locks its
   screenshot files while running), converts everything, then reopens
   Steam and opens the output folder so you can confirm the files are
   there.
5. Open Steam's screenshot uploader for that game - your converted
   shots will show up with the correct date.

Your Steam folder, UserData ID, and last App ID are remembered between
runs in a small `ps4_to_steam_config.json` next to the exe.

---

## Building the exe yourself

You need a Windows PC with Python 3.9+ (from
[python.org](https://www.python.org/downloads/) - check "Add python.exe
to PATH" during setup). Then, in this folder:

```
build_exe.bat
```

That installs Pillow, piexif, and PyInstaller, and produces a single
`PS4ToSteamTool.exe` in the `dist` folder - copy that one file
anywhere, it's fully self-contained.

Every push also runs the tests and builds the `.exe` on a Windows
machine with GitHub Actions, and tagged versions are published on the
Releases page.

### Trying it without Steam or a PS4

1. Make a fake Steam folder, e.g. `C:\FakeSteam\userdata\12345678`.
2. Put a few images in another folder and name them like PS4
   screenshots, e.g. `Some Game_20220708155658.jpg`.
3. In the tool, set the Steam folder to `C:\FakeSteam`, click Refresh,
   enter any App ID (e.g. `268910`), untick the Steam close/reopen
   boxes, and convert.
4. Check `C:\FakeSteam\userdata\12345678\760\remote\268910\screenshots`:
   files should be renamed to `20220708155658_1.jpg`, with a 200px-wide
   copy in `thumbnails`, and the file's Date Taken set to 2022-07-08.

### Running from source instead

```
pip install -r requirements.txt
python ps4_to_steam_gui.py
```

---

## How it works now

- **Pillow** for image conversion (JPG/PNG/BMP -> JPG) and thumbnail
  generation.
- **piexif** for writing the EXIF "Date Taken" tags.
- Windows file-timestamp APIs (via `ctypes`) for Date Created / Date
  Modified.
- **Tkinter** (built into Python) for the UI, with a small theme in
  `ui_theme.py`.

`ps4_to_steam_core.py` has no GUI dependencies and can be tested on its
own - see `tests/test_core.py` for a runnable set of checks against the
date-parsing and conversion pipeline.

---

## Contributing

Contributions are welcome. Feel free to fork the repository, submit
issues, or open pull requests with improvements or bug fixes.
