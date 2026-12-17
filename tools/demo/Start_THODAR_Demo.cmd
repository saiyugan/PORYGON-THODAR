@echo off
rem THODAR final demonstration launcher (local only, synthetic data).
rem 1. starts the THODAR backend on 127.0.0.1:8772 against the ISOLATED demo database in E:\THODAR_demo
rem 2. opens the THODAR Field application (real Electron app, ASHA worker / nurse) in its own window
rem Nothing is exposed to the network. Close the backend window to stop it.
setlocal
set REPO=%~dp0..\..
set DEMO=E:\THODAR_demo
set PY=C:\Users\9a34s\khacks-data\venv\Scripts\python.exe
set ELECTRON=E:\THODAR_runtime\node_modules\electron\dist\electron.exe

if not exist "%DEMO%\thodar_demo.db" ( echo Demo database missing: run tools\demo\Build_THODAR_Demo_Data.cmd first & pause & exit /b 1 )
if not exist "%ELECTRON%" ( echo Electron runtime missing at %ELECTRON% & pause & exit /b 1 )

rem keep all app caches on E: (C: is nearly full)
set TEMP=E:\THODAR_runtime\tmp
set TMP=E:\THODAR_runtime\tmp
set KHACKS_USER_DATA=E:\THODAR_demo\app-userdata
rem VS Code terminals set this, and it would make Electron run as plain Node
set ELECTRON_RUN_AS_NODE=

curl -s -m 2 http://127.0.0.1:8772/health >nul 2>&1
if errorlevel 1 (
  echo Starting THODAR backend on http://127.0.0.1:8772 ...
  start "THODAR backend (demo, port 8772) - close to stop" /D "%REPO%\backend" cmd /c "set THODAR_ENV=development&& set THODAR_DB_URL=sqlite:///E:/THODAR_demo/thodar_demo.db&& set THODAR_DOCS_DIR=E:\THODAR_demo\documents&& set THODAR_PUBLIC_BASE_URL=http://127.0.0.1:8772&& set PYTHONDONTWRITEBYTECODE=1&& "%PY%" -B -m uvicorn thodar.main:app --host 127.0.0.1 --port 8772"
  for /l %%i in (1,1,30) do (
    curl -s -m 2 http://127.0.0.1:8772/health >nul 2>&1 && goto up
    timeout /t 1 >nul
  )
  echo The backend did not start. Check the backend window. & pause & exit /b 1
)
:up
echo THODAR backend is running. Opening THODAR Field...
start "" "%ELECTRON%" "%REPO%\desktop" --thodar-field --thodar-url=http://127.0.0.1:8772 --demo-dir=%DEMO%
endlocal
