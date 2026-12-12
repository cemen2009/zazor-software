@echo off
chcp 65001 >nul
rem Starts the API (port 8000) in its own window, then the UI (port 5180).
rem Needs: uv, Node.js, Postgres (docker compose up -d db) and a .env file (copy .env.example).
if not exist "%~dp0.env" (
  echo Немає файлу .env: скопіюйте .env.example у .env і заповніть.
  pause
  exit /b 1
)
pushd "%~dp0backend"
call uv run alembic upgrade head
start "ZAZOR API" cmd /k uv run uvicorn app.main:create_app --factory --port 8000
popd
cd /d "%~dp0frontend"
if not exist node_modules (
  echo Встановлюю залежності...
  call npm ci
)
start "" http://localhost:5180
call npm run dev
