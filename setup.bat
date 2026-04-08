@echo off
chcp 65001 > nul
echo [INFO] Claude 토큰 위젯 환경 세팅을 시작합니다...

cd /d "%~dp0"

if not exist "venv" (
    echo [INFO] 가상환경을 생성합니다...
    python -m venv venv
)

call venv\Scripts\activate
echo [INFO] 패키지를 설치합니다...
pip install --upgrade pip --quiet
pip install -r requirements.txt --quiet

echo.
echo [완료] 설치가 끝났습니다.
echo       run.bat 을 실행하면 위젯이 시작됩니다.
echo.
pause
