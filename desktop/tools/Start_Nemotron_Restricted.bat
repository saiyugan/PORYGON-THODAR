@echo off
rem K! Hacks Monitor - start the local Nemotron model with a RESTRICTED CORS policy.
rem Same model, runtime and settings as C:\AI\Start_Nemotron.bat (which is left unchanged),
rem plus:
rem   --cors-origins  only the hosted dashboard and the local dashboard server may call it
rem                   from a web page (the desktop app does not need CORS at all: it calls
rem                   the model from its main process, not from a page)
rem   --no-cors-credentials  never send cookies/credentials cross-origin
rem   --host 127.0.0.1       loopback only: nothing on your network can reach it
rem Note: the dashboard opened by double-clicking index.html (file://) has origin "null"
rem and will be refused; use http://127.0.0.1:8000 or the desktop app instead.
title Nemotron (CPU, restricted CORS) - close this window to stop
set LLAMA="%LOCALAPPDATA%\Microsoft\WinGet\Packages\ggml.llamacpp_Microsoft.Winget.Source_8wekyb3d8bbwe\llama-server.exe"
set MODEL="C:\AI\models\NVIDIA-Nemotron3-Nano-4B-Q4_K_M.gguf"
if not exist %LLAMA% ( echo llama-server.exe not found at %LLAMA% & pause & exit /b 1 )
if not exist %MODEL% ( echo Model not found at %MODEL% & pause & exit /b 1 )
echo Starting Nemotron 3 Nano 4B on http://127.0.0.1:8080 (CPU only, restricted CORS)...
%LLAMA% -m %MODEL% -c 4096 -ngl 0 -dev none -t 10 --host 127.0.0.1 --port 8080 --reasoning off --no-webui ^
  --cors-origins https://khacks-dashboard.vercel.app,http://127.0.0.1:8000,http://localhost:8000 --no-cors-credentials
