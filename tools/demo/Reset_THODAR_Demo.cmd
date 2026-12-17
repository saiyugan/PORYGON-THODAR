@echo off
rem Restore the THODAR demo database to its starting state (before a fresh run-through).
rem Stop the backend window first. The current demo database is KEPT under a timestamped name.
setlocal
set DEMO=E:\THODAR_demo
curl -s -m 2 http://127.0.0.1:8772/health >nul 2>&1 && ( echo Stop the THODAR backend window first. & pause & exit /b 1 )
if not exist "%DEMO%\thodar_demo_pristine.db" ( echo Pristine copy missing. & pause & exit /b 1 )
for /f %%t in ('powershell -NoProfile -Command "Get-Date -Format yyyyMMdd-HHmmss"') do set TS=%%t
if exist "%DEMO%\thodar_demo.db" ren "%DEMO%\thodar_demo.db" "thodar_demo_used_%TS%.db"
copy /y "%DEMO%\thodar_demo_pristine.db" "%DEMO%\thodar_demo.db" >nul
echo Demo database restored. Previous run kept as thodar_demo_used_%TS%.db
endlocal
