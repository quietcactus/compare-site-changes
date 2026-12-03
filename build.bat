@echo off
cd /d "%~dp0"
.venv\Scripts\pyinstaller --noconfirm --onefile --name wp-site-compare --add-data "wpcompare/static;wpcompare/static" --hidden-import tkinter --hidden-import tkinter.filedialog run.py
