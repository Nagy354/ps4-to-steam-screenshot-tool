@echo off
REM ---------------------------------------------------------------------
REM PS4-to-Steam Screenshot Tool - one-click Windows build
REM
REM Run this ON WINDOWS, with Python 3.9+ installed (get it from
REM python.org - tick "Add python.exe to PATH" during install).
REM It installs the few needed packages and produces a single portable
REM PS4ToSteamTool.exe in the "dist" folder. No ImageMagick or exiftool
REM install is needed - everything is bundled into the exe.
REM ---------------------------------------------------------------------

where python >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python was not found on PATH.
    echo         Install it from https://www.python.org/downloads/ and
    echo         make sure "Add python.exe to PATH" is checked, then
    echo         run this script again.
    pause
    exit /b 1
)

echo Installing dependencies (Pillow, piexif, PyInstaller)...
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
if errorlevel 1 (
    echo [ERROR] pip install failed - see the messages above.
    pause
    exit /b 1
)

echo.
echo Building PS4ToSteamTool.exe ...
python -m PyInstaller --onefile --windowed --icon assets/icon.ico --name PS4ToSteamTool ps4_to_steam_gui.py
if errorlevel 1 (
    echo [ERROR] PyInstaller failed - see the messages above.
    pause
    exit /b 1
)

echo.
echo  ====================================
echo   Done! PS4ToSteamTool.exe is in the "dist" folder.
echo   Copy that one file anywhere - it's fully portable.
echo  ====================================
echo.
pause
