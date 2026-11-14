@echo off
setlocal EnableExtensions
chcp 65001 >nul

set "ROOT=%~dp0"
set "PY=%ROOT%.venv\Scripts\python.exe"
set "DESKTOP=%ROOT%desktop"
set "ELECTRON=%DESKTOP%\node_modules\electron\dist\electron.exe"
set "UPDIR=%ROOT%frontend\.output\public"
set "PORT=10399"

if not exist "%PY%" (
  echo [ERROR] missing .venv python: %PY%
  pause & exit /b 1
)
if not exist "%ELECTRON%" (
  echo [ERROR] missing electron: %ELECTRON%
  pause & exit /b 1
)
if not exist "%UPDIR%\index.html" (
  echo [ERROR] missing built UI: %UPDIR%\index.html
  pause & exit /b 1
)

rem ---- clean-room switches: no broker / client.dll / wce_integrity.pyd / lease ----
set "WECHAT_TOOL_DATA_DIR=%ROOT%"
set "WECHAT_TOOL_PORT=%PORT%"
set "WECHAT_TOOL_STATIC_UI=1"
set "WECHAT_TOOL_UI_DIR=%UPDIR%"
set "WCE_FREE_BACKEND=1"
set "WCE_FREE_DECRYPT=1"
set "WCE_FREE_OUTPUT_DIR=%ROOT%output\databases_wce_free"
set "PYTHONIOENCODING=utf-8"

echo ============================================================
echo  WeChatDataAnalysis - clean-room DESKTOP mode
echo  root : %ROOT%
echo  port : %PORT%
echo ============================================================

echo [1/3] starting clean-room backend in a separate window ...
start "WCE_FREE_BACKEND" /min "%ROOT%_run_backend.bat"

echo [2/3] warming up (desktop will wait for /api/health by itself) ...
"%SystemRoot%\System32\timeout.exe" /t 8 /nobreak >nul

echo [3/3] launching desktop window ...
cd /d "%DESKTOP%"
"%ELECTRON%" "%DESKTOP%"

echo desktop closed, stopping backend ...
"%SystemRoot%\System32\taskkill.exe" /FI "WINDOWTITLE eq WCE_FREE_BACKEND*" /T /F >nul 2>&1
for /f "tokens=5" %%p in ('"%SystemRoot%\System32\netstat.exe" -ano ^| findstr ":%PORT%" ^| findstr "LISTENING"') do "%SystemRoot%\System32\taskkill.exe" /PID %%p /T /F >nul 2>&1
endlocal
exit /b 0