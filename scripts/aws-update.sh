#!/bin/sh
# Update the site on the EC2 server:  ~/outfit-ideas/scripts/aws-update.sh
# Pulls the latest code, rebuilds, repairs saved links, refreshes Lazada prices,
# and makes sure the 6-hourly price timer is installed.
set -e
cd "$(dirname "$0")/.."
DC="sudo docker compose -f docker-compose.yml -f docker-compose.https.yml"
git pull -q
$DC up -d --build web
sleep 12
$DC exec -T web flask --app outfit repair-links
$DC exec -T web flask --app outfit refresh-prices

if [ ! -f /etc/systemd/system/outfit-prices.timer ]; then
  DIR=$(pwd)
  printf '[Unit]\nDescription=Refresh Lazada prices\n[Service]\nType=oneshot\nWorkingDirectory=%s\nExecStart=/usr/bin/docker compose -f docker-compose.yml -f docker-compose.https.yml exec -T web flask --app outfit refresh-prices\n' "$DIR" | sudo tee /etc/systemd/system/outfit-prices.service >/dev/null
  printf '[Unit]\nDescription=Refresh Lazada prices every 6 hours\n[Timer]\nOnBootSec=10min\nOnUnitActiveSec=6h\n[Install]\nWantedBy=timers.target\n' | sudo tee /etc/systemd/system/outfit-prices.timer >/dev/null
  sudo systemctl daemon-reload
  sudo systemctl enable --now outfit-prices.timer
fi
echo "Updated. $(curl -s https://${DOMAIN:-taenglook.duckdns.org}/healthz)"
