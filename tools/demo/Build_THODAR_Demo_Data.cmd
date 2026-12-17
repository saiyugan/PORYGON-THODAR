@echo off
rem Build the isolated synthetic THODAR demo database in E:\THODAR_demo (only if it does not exist yet).
cd /d "%~dp0..\..\backend"
set PYTHONDONTWRITEBYTECODE=1
"C:\Users\9a34s\khacks-data\venv\Scripts\python.exe" -B -m thodar.seed_field_demo --out E:\THODAR_demo
pause
