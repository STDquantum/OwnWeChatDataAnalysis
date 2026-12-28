@echo off
setlocal EnableExtensions
chcp 65001 >nul
cd /d "%~dp0"
set "WECHAT_TOOL_DATA_DIR=%~dp0"
set "WECHAT_TOOL_OUTPUT_DIR=%~dp0output"
set "WECHAT_TOOL_DESKTOP_PROFILE=%~dp0.local-desktop-profile"
set "WECHAT_TOOL_PORT=10499"
set "WECHAT_TOOL_STATIC_UI=1"
if /I "%~1"=="--hot" set "WECHAT_TOOL_STATIC_UI=0"
set "NUXT_HOST=127.0.0.1"
set "WCE_FREE_BACKEND=1"
set "WCE_FREE_DECRYPT=1"
set "WCE_FREE_OUTPUT_DIR=%~dp0output\databases_wce_free"
set "PYTHONIOENCODING=utf-8"

if not exist ".venv\Scripts\python.exe" (
  echo Missing Python environment. Run uv sync --locked
  pause
  exit /b 1
)
if "%WECHAT_TOOL_STATIC_UI%"=="0" goto check_nuxt
if /I "%~1"=="--build" goto check_nuxt
if exist "frontend\.output\public\index.html" if exist "frontend\.output\public\_nuxt\" goto launch

:check_nuxt
if not exist "frontend\node_modules\@nuxt\cli\bin\nuxi.mjs" (
  echo Missing Nuxt. Run npm --prefix frontend ci
  pause
  exit /b 1
)
if "%WECHAT_TOOL_STATIC_UI%"=="0" goto launch
echo Building desktop UI...
pushd frontend
node node_modules\@nuxt\cli\bin\nuxi.mjs generate
if errorlevel 1 (
  popd
  pause
  exit /b 1
)
popd

:launch
node desktop\scripts\dev.cjs --local-backend
if errorlevel 1 (
  pause
  exit /b 1
)
