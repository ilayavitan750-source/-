#!/bin/sh
cd "$(dirname "$0")"
if [ ! -f .env ]; then printf "Choose a password for the site: "; read PW; echo "APP_PASSWORD=$PW" > .env; fi
docker compose up -d --build || { echo "Docker is not running. Install Docker Desktop and try again."; exit 1; }
echo "First start downloads ~7 GB of models (20-40 min). Open http://localhost:8000"
