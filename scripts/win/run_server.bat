@echo off
chcp 65001 >nul
cd /d "%~dp0..\.."
set "PYTHONIOENCODING=utf-8"
set "PYTHONUTF8=1"
if not exist .venv (echo Chua cai dat, dang chay scripts\win\setup.bat... & call scripts\win\setup.bat)
call .venv\Scripts\activate.bat
set "TEMP=%CD%\.tmp"
set "TMP=%CD%\.tmp"
netstat -ano | findstr /r /c:":8000 .*LISTENING" >nul
if not errorlevel 1 (
  echo.
  echo Cong 8000 dang duoc chuong trinh khac dung, co the la server ban cu:
  for /f "tokens=5" %%p in ('netstat -ano ^| findstr /r /c:":8000 .*LISTENING"') do tasklist /fi "PID eq %%p" /nh
  echo.
  choice /c YN /m "Tat chuong trinh do de chay server moi"
  if errorlevel 2 exit /b 1
  for /f "tokens=5" %%p in ('netstat -ano ^| findstr /r /c:":8000 .*LISTENING"') do taskkill /f /pid %%p
  timeout /t 2 /nobreak >nul
)
python software\server\seed_demo.py
start "" http://127.0.0.1:8000/
echo Server dang chay tai http://127.0.0.1:8000  (Web Admin: /web  API docs: /docs)
echo Nhan Ctrl+C de dung.
python -m uvicorn asgi:app --app-dir software\server --host 0.0.0.0 --port 8000
pause
