@echo off
chcp 65001 >nul
cd /d "%~dp0..\..\software\desktop"
where node >nul 2>nul || ( echo Chua cai Node.js 22.12 tro len. Tai tai nodejs.org & pause & exit /b 1 )
if not exist node_modules call npm ci
if errorlevel 1 ( echo LOI cai thu vien & pause & exit /b 1 )
call npm start
if errorlevel 1 pause
