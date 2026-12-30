@echo off
chcp 65001 >nul
cd /d "%~dp0..\.."
set "PYTHONIOENCODING=utf-8"
set "PYTHONUTF8=1"
set "PYHOME="
for /f "usebackq tokens=1,* delims== " %%a in (".venv\pyvenv.cfg") do if /i "%%a"=="home" set "PYHOME=%%b"
if not exist "%PYHOME%\python.exe" (echo Khong tim thay Python goc, hay dung run_wokwi_bridge.bat & pause & exit /b 1)
set "PYTHONPATH=%CD%\.venv\Lib\site-packages"
set "ARGS=%*"
if "%~1"=="" set "ARGS=--topic faceattend-do81edp"
echo Cau noi Wokwi ^<-^> server FaceAttend (can chay server truoc, chi mo MOT cua so cau noi)
"%PYHOME%\python.exe" -u scripts\wokwi_bridge.py %ARGS%
pause
