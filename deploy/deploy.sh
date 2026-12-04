#!/bin/sh
# Installed on the host as /home/redclaw/lablinker-deploy.sh and run as the SSH forced command for the
# CI deploy key. The key can do nothing else. The only input is a commit id (hex), checked here.
set -eu
SHA="${SSH_ORIGINAL_COMMAND:-}"
case "$SHA" in ""|*[!0-9a-f]*) echo "usage: <commit sha>"; exit 2;; esac
[ "${#SHA}" -ge 7 ] && [ "${#SHA}" -le 40 ] || { echo "bad sha length"; exit 2; }
DIR=/home/redclaw/lablinker
cd "$DIR"
if [ ! -d src/.git ]; then git clone -q https://git.redclaw.dev/osobh/lablinker.git src; fi
cd src && git fetch -q origin && git checkout -q --detach "$SHA" && cd ..
cp -f "$DIR/.env" src/.env
docker compose -f src/deploy/docker-compose.prod.yml up -d --build
for i in 1 2 3 4 5 6 7 8 9 10; do
  if docker run --rm --network lablinker_default curlimages/curl -fsS http://lablinker:8000/api/health; then echo; echo "deployed $SHA"; exit 0; fi
  sleep 3
done
echo "health check failed"; exit 1
