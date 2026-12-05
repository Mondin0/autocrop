#!/usr/bin/env bash
# Chequeo de salud de solo lectura para el stack local de Autocrop.
# Devuelve exit 0 si todo esta sano, exit 1 si hay algun fallo.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

read_env_var() {
  local key="$1" default="$2" val=""
  if [[ -n "${!key:-}" ]]; then
    printf '%s\n' "${!key}"
    return
  fi
  if [[ -f "$ROOT_DIR/.env" ]]; then
    val="$(grep -E "^[[:space:]]*${key}=" "$ROOT_DIR/.env" | tail -n 1 | cut -d= -f2- | tr -d '\r' || true)"
    val="${val#\"}" ; val="${val%\"}"
    val="${val#\'}" ; val="${val%\'}"
  fi
  printf '%s\n' "${val:-$default}"
}

API_PORT="$(read_env_var AUTOCROP_API_PORT 8000)"
FRONTEND_PORT="$(read_env_var AUTOCROP_FRONTEND_PORT 8080)"
OLLAMA_MODEL="$(read_env_var AUTOCROP_OLLAMA_MODEL lfm3-vl)"
VLM_REPLICAS="$(read_env_var AUTOCROP_VLM_REPLICAS 8)"
VLM_PORT_START="$(read_env_var AUTOCROP_VLM_PORT_START 8081)"

FAILURES=0
ok()   { printf '[OK]   %s\n' "$1"; }
warn() { printf '[WARN] %s\n' "$1"; }
fail() { printf '[FAIL] %s\n' "$1"; FAILURES=$((FAILURES + 1)); }

if ! command -v docker >/dev/null 2>&1; then
  fail "docker CLI no encontrado en PATH"
  exit 1
fi

printf '=== 1. Contenedores ===\n'
for name in autocrop-redis autocrop-rustfs autocrop-vlm autocrop-api autocrop-worker autocrop-frontend; do
  if ! docker inspect "$name" >/dev/null 2>&1; then
    fail "$name: no existe (stack no levantado)"
    continue
  fi
  state="$(docker inspect -f '{{.State.Status}}' "$name")"
  health="$(docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}' "$name")"
  if [[ "$state" != "running" ]]; then
    fail "$name: estado=$state"
  elif [[ "$health" == "unhealthy" ]]; then
    fail "$name: running pero unhealthy"
  elif [[ "$health" == "starting" ]]; then
    warn "$name: running (healthcheck starting)"
  else
    ok "$name: $state (health=$health)"
  fi
done

printf '\n=== 2. Endpoints y dependencias ===\n'
if command -v curl >/dev/null 2>&1; then
  if curl -fsS --max-time 5 "http://127.0.0.1:${API_PORT}/health" >/dev/null 2>&1; then
    ok "API responde en 127.0.0.1:${API_PORT}/health"
  else
    fail "API no responde en 127.0.0.1:${API_PORT}/health"
  fi

  if curl -fsS --max-time 5 "http://127.0.0.1:${FRONTEND_PORT}/" >/dev/null 2>&1; then
    ok "Frontend responde en 127.0.0.1:${FRONTEND_PORT}/"
  else
    fail "Frontend no responde en 127.0.0.1:${FRONTEND_PORT}/"
  fi
else
  warn "curl no disponible; omitiendo chequeos HTTP locales"
fi

if docker exec autocrop-redis redis-cli ping >/dev/null 2>&1; then
  q_len="$(docker exec autocrop-redis redis-cli LLEN jobs:queue 2>/dev/null || echo "?")"
  a_len="$(docker exec autocrop-redis redis-cli LLEN jobs:active 2>/dev/null || echo "?")"
  ok "Redis responde PONG (queue=$q_len, active=$a_len)"
else
  fail "Redis no responde a PING"
fi

if docker exec autocrop-rustfs curl -fsS --max-time 5 http://localhost:9000/health >/dev/null 2>&1; then
  ok "RustFS responde /health"
else
  fail "RustFS no responde /health"
fi

printf '\n=== 3. VLM acelerado (%s, %s replicas llama-server) ===\n' "$OLLAMA_MODEL" "$VLM_REPLICAS"
if docker inspect autocrop-vlm >/dev/null 2>&1; then
  ready_count="$(docker exec autocrop-vlm bash -c "
    ok=0
    for ((i=0; i<${VLM_REPLICAS}; i++)); do
      p=\$((${VLM_PORT_START} + i))
      if exec 3<>/dev/tcp/127.0.0.1/\$p 2>/dev/null; then
        printf 'GET /health HTTP/1.0\r\nHost: localhost\r\n\r\n' >&3
        if grep -q '200 OK' <&3; then ok=\$((ok + 1)); fi
        exec 3>&-
      fi
    done
    echo \$ok
  " 2>/dev/null || echo 0)"
  if [[ "$ready_count" == "$VLM_REPLICAS" ]]; then
    ok "autocrop-vlm: ${ready_count}/${VLM_REPLICAS} replicas llama-server listas en :${VLM_PORT_START}..:$((VLM_PORT_START + VLM_REPLICAS - 1))"
  else
    fail "autocrop-vlm: solo ${ready_count}/${VLM_REPLICAS} replicas listas"
  fi
else
  fail "autocrop-vlm no existe"
fi

printf '\n=== 4. Disco y volumenes ===\n'
df -h "$ROOT_DIR" | awk 'NR==1 || NR==2 {print "  " $0}'
docker system df -v 2>/dev/null | awk '
  /^VOLUME NAME/ {show=1; print "  " $0; next}
  show && NF==0 {show=0}
  show && /autocrop_/ {print "  " $0}
' || true

printf '\n=== Resumen ===\n'
if (( FAILURES == 0 )); then
  printf 'Estado general: SANO (0 fallos)\n'
  exit 0
else
  printf 'Estado general: CON PROBLEMAS (%d fallo/s)\n' "$FAILURES"
  exit 1
fi
