@echo off
setlocal
chcp 65001 >nul
call "%~dp0启动桌面版.bat" --hot
exit /b %errorlevel%
