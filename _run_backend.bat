@echo off
rem clean-room backend launcher (called by 启动桌面版.bat, inherits env)
cd /d "%~dp0"
".venv\Scripts\python.exe" main.py
