@echo off
rem Agri platform - second public endpoint (Tailscale Funnel -> https://pc-20251018bohh.tail83f79e.ts.net)
rem Uses the ASCII junction C:\agri so this bat never touches a non-ASCII path.
rem waitress (multi-threaded) instead of the Flask dev server: a map page pulls 10+ tiles at once.
set PORT=18080
cd /d C:\agri\cloud
set PY=C:\Users\Administrator\.workbuddy\binaries\python\versions\3.13.12.old.11036\python.exe
"%PY%" serve_funnel.py >> C:\agri\.cloud-runtime\funnel_app.log 2>&1
