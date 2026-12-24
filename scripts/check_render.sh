#!/bin/bash
# Run the container with the limits of Render's free plan: 512 MB of memory and 0.1 CPU.
set -euo pipefail
docker build -q -t hrcm .
docker network create render
docker run -d --name render-db --network render -e POSTGRES_PASSWORD=ci-only postgres:16
until docker exec render-db pg_isready -h localhost -U postgres; do sleep 1; done
docker run -d --name render-web --network render -p 10000:10000 --memory 512m --memory-swap 512m --cpus 0.1 \
  -e PORT=10000 -e RENDER_EXTERNAL_HOSTNAME=hrcm.example.com \
  -e DATABASE_URL=postgresql://postgres:ci-only@render-db/postgres \
  -e DJANGO_SECRET_KEY="$(openssl rand -base64 32)" -e DJANGO_DEBUG=false -e DJANGO_HTTPS=true \
  -e DEMO_ACCESS=true -e WEB_WORKERS=1 -e WEB_TIMEOUT=120 \
  -e DJANGO_SUPERUSER_USERNAME=admin -e DJANGO_SUPERUSER_EMAIL=admin@example.com \
  -e DJANGO_SUPERUSER_PASSWORD="$(openssl rand -hex 16)" hrcm

wait_ready() {
  local start=$SECONDS
  until curl -sf -m 5 http://localhost:10000/readyz > /dev/null; do
    if [ "$(docker inspect -f '{{.State.Running}}' render-web)" != true ] || ((SECONDS - start > 840)); then
      docker logs --tail 100 render-web
      docker inspect -f 'Out of memory: {{.State.OOMKilled}}' render-web
      exit 1
    fi
    sleep 2
  done
  echo "$1: ready after $((SECONDS - start)) seconds"
}
page() {
  curl -sf -m 60 -o /tmp/page -w "$1 %{http_code} %{time_total}s\n" \
    -H "Host: hrcm.example.com" -H "X-Forwarded-Proto: https" "http://localhost:10000$1"
}
wait_ready "First start"
docker restart -t 5 render-web > /dev/null
wait_ready "Waking up"
page /demo/ && grep -q "Healthcare Revenue Cycle Management" /tmp/page
page /demo/model.json
page /api/docs/
page /admin/login/
token=$(curl -sf -X POST -H "Host: hrcm.example.com" -H "X-Forwarded-Proto: https" http://localhost:10000/api/demo-token/ | sed 's/.*"access":"\([^"]*\)".*/\1/')
for path in /api/cycle/ /api/cycle/bills/830/; do
  curl -sf -m 60 -o /tmp/live -w "$path %{http_code} %{time_total}s %{size_download} bytes\n" -H "Authorization: Bearer $token" \
    -H "Host: hrcm.example.com" -H "X-Forwarded-Proto: https" "http://localhost:10000$path"
  grep -o '"source":.*' /tmp/live
done
curl -s -o /dev/null -w "http redirect: %{http_code}\n" -H "Host: hrcm.example.com" http://localhost:10000/demo/ | grep 301
curl -s -o /dev/null -w "wrong host: %{http_code}\n" -H "Host: evil.example" -H "X-Forwarded-Proto: https" http://localhost:10000/demo/ | grep 400
docker stats --no-stream --format 'Memory: {{.MemUsage}}' render-web
