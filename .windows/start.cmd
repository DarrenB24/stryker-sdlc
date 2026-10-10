@echo off
rem Starts the app on Windows (API, worker, web page) and opens it. Close this window to stop it.
rem Needs Node 22.12+ and a .venv with Python 3.12+; see PROTOTYPE.md.
cd /d "%~dp0.."
set "NODE=node"
if exist "%USERPROFILE%\tools\node-v22.23.3-win-x64\node.exe" set "NODE=%USERPROFILE%\tools\node-v22.23.3-win-x64\node.exe"
start "" http://127.0.0.1:5173
"%NODE%" .windows\dev.mjs
