@echo off
chcp 65001 >nul
cd /d "%~dp0..\.."
set "PYTHONIOENCODING=utf-8"
set "PYTHONUTF8=1"
set "PYHOME="
for /f "usebackq tokens=1,* delims== " %%a in (".venv\pyvenv.cfg") do if /i "%%a"=="home" set "PYHOME=%%b"
if not exist "%PYHOME%\python.exe" (echo Khong tim thay Python goc, hay dung run_server.bat & pause & exit /b 1)
set "PYTHONPATH=%CD%\.venv\Lib\site-packages"
set "TEMP=%CD%\.tmp"
set "TMP=%CD%\.tmp"
set "PORT=8000"
if not "%~1"=="" set "PORT=%~1"
netstat -ano | findstr /r /c:":%PORT% .*LISTENING" >nul
if not errorlevel 1 (echo Cong %PORT% dang co server chay, khong can mo them. & pause & exit /b 1)
"%PYHOME%\python.exe" software\server\seed_demo.py
if "%~1"=="" start "" http://127.0.0.1:8000/
echo Server dang chay tai http://127.0.0.1:%PORT%
echo Nhan Ctrl+C de dung.
"%PYHOME%\python.exe" -m uvicorn asgi:app --app-dir software\server --host 0.0.0.0 --port %PORT%
pause
