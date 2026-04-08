@echo off
cd /d "%~dp0"

set PYTHON=C:\Users\kang9\AppData\Local\Programs\Python\Python313\python.exe

if not exist "%PYTHON%" (
    echo Python not found: %PYTHON%
    pause & exit /b 1
)

if not exist "venv" (
    "%PYTHON%" -m venv venv
)

venv\Scripts\python.exe -m pip install --upgrade pip --quiet
venv\Scripts\python.exe -m pip install -r requirements.txt --quiet

echo Done. Run run.bat to start widget.
pause
