@echo off
chcp 65001 >nul
cd /d "%~dp0frontend"
if not exist node_modules (
  echo Встановлюю залежності...
  call npm install
)
start "" http://localhost:5180
call npm run dev
