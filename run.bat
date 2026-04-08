@echo off
cd /d "%~dp0"

if exist "venv\Scripts\pythonw.exe" (
    start "" venv\Scripts\pythonw.exe src\widget.py
) else (
    start "" C:\Users\kang9\AppData\Local\Programs\Python\Python313\pythonw.exe src\widget.py
)
