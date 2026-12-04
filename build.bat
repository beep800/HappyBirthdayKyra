@echo off
rem Builds "dist\Kyra's Auto-Clicker.exe" (a single file with all artwork bundled in).
rem Run from this folder, with the requirements installed:  pip install -r requirements.txt pyinstaller
python -m PyInstaller --noconfirm --onefile --windowed ^
    --name "Kyra's Auto-Clicker" ^
    --icon assets\icon.ico ^
    --add-data "assets;assets" ^
    auto_clicker.py
