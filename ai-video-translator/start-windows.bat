@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist .env (
  set /p PW=Choose a password for the site: 
  call echo APP_PASSWORD=%%PW%%> .env
)
docker compose up -d --build
if errorlevel 1 (
  echo.
  echo Docker is not running. Install Docker Desktop from docker.com, open it, and run this file again.
  pause
  exit /b 1
)
echo.
echo The first start downloads about 7 GB of models - this can take 20-40 minutes.
echo Open http://localhost:8000 in your browser.
start http://localhost:8000
pause
