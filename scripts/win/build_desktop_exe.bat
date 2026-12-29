@echo off
rem Dong goi app Desktop (Electron) thanh 1 file FaceAttendDesktop.exe, roi mo thu.
rem Dung: scripts\win\build_desktop_exe.bat          (bam dup cung duoc)
rem       scripts\win\build_desktop_exe.bat nopause  (goi tu script khac)
chcp 65001 >nul
setlocal
cd /d "%~dp0..\..\software\desktop"
where node >nul 2>nul || ( echo LOI: Chua cai Node.js 22.12 tro len. Tai tai nodejs.org & goto fail )

echo [1/3] Cai thu vien ...
call npm ci --no-audit --no-fund
if errorlevel 1 ( echo LOI: Loi cai thu vien. & goto fail )

echo [2/3] Dong goi ...
call npm run dist
if errorlevel 1 ( echo LOI: Loi dong goi. & goto fail )

echo [3/3] Mo thu file .exe ...
start "" /wait dist\FaceAttendDesktop.exe --self-test
if errorlevel 1 ( echo LOI: File .exe khong mo duoc. & goto fail )

echo.
echo Xong: software\desktop\dist\FaceAttendDesktop.exe
if /i not "%~1"=="nopause" pause
exit /b 0

:fail
if /i not "%~1"=="nopause" pause
exit /b 1
