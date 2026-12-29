@echo off
rem Dong goi app Desktop thanh 1 file FaceAttendDesktop.exe, roi mo thu.
rem Dung: scripts\win\build_desktop_exe.bat          (bam dup cung duoc)
rem       scripts\win\build_desktop_exe.bat nopause  (goi tu script khac)
chcp 65001 >nul
setlocal
cd /d "%~dp0..\.."
set "PYTHONUTF8=1"
set "VPY=%CD%\.venv-exe\Scripts\python.exe"

if not exist "%VPY%" (
  echo [1/4] Tao moi truong .venv-exe ...
  py -3.12 -m venv .venv-exe >nul 2>nul || python -m venv .venv-exe
)
if not exist "%VPY%" ( echo LOI: Khong tao duoc .venv-exe. Cai Python 3.12 tu python.org, tich Add to PATH. & goto fail )

cd software\desktop
echo [2/4] Cai thu vien ...
"%VPY%" -m pip install -q --disable-pip-version-check -r requirements-build.txt
if errorlevel 1 ( echo LOI: Loi cai thu vien. & goto fail )

echo [3/4] Dong goi ...
"%VPY%" -m PyInstaller --noconfirm --clean --onefile --windowed --name FaceAttendDesktop run_desktop.py
if errorlevel 1 ( echo LOI: Loi dong goi. & goto fail )

echo [4/4] Mo thu file .exe ...
start "" /wait dist\FaceAttendDesktop.exe --self-test
if errorlevel 1 ( echo LOI: File .exe khong mo duoc. & goto fail )

echo.
echo Xong: software\desktop\dist\FaceAttendDesktop.exe
if /i not "%~1"=="nopause" pause
exit /b 0

:fail
if /i not "%~1"=="nopause" pause
exit /b 1
