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

FAILURES=0
ok()   { printf '[OK]   %s\n' "$1"; }
warn() { printf '[WARN] %s\n' "$1"; }
fail() { printf '[FAIL] %s\n' "$1"; FAILURES=$((FAILURES + 1)); }

if ! command -v docker >/dev/null 2>&1; then
  fail "docker CLI no encontrado en PATH"
  exit 1
fi

printf '=== 1. Contenedores ===\n'
for name in autocrop-redis autocrop-rustfs autocrop-ollama autocrop-api autocrop-worker autocrop-frontend; do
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

if docker inspect autocrop-ollama-pull >/dev/null 2>&1; then
  p_state="$(docker inspect -f '{{.State.Status}}' autocrop-ollama-pull)"
  p_exit="$(docker inspect -f '{{.State.ExitCode}}' autocrop-ollama-pull)"
  if [[ "$p_state" == "exited" && "$p_exit" == "0" ]]; then
    ok "autocrop-ollama-pull: completado (exit 0)"
  elif [[ "$p_state" == "running" ]]; then
    warn "autocrop-ollama-pull: descargando modelo ($OLLAMA_MODEL)..."
  else
    fail "autocrop-ollama-pull: estado=$p_state exit=$p_exit"
  fi
else
  warn "autocrop-ollama-pull: no existe"
fi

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

printf '\n=== 3. Ollama y modelo (%s) ===\n' "$OLLAMA_MODEL"
if docker exec autocrop-ollama ollama list >/dev/null 2>&1; then
  if docker exec autocrop-ollama ollama show "$OLLAMA_MODEL" >/dev/null 2>&1; then
    ok "Modelo '$OLLAMA_MODEL' disponible en autocrop-ollama"
  else
    fail "Modelo '$OLLAMA_MODEL' NO esta presente en autocrop-ollama (ver logs de autocrop-ollama-pull)"
  fi
  loaded="$(docker exec autocrop-ollama ollama ps 2>/dev/null | tail -n +2 | sed '/^[[:space:]]*$/d' || true)"
  if [[ -n "$loaded" ]]; then
    ok "Modelo cargado en memoria:"
    printf '%s\n' "$loaded" | sed 's/^/       /'
  else
    ok "Ollama listo (sin modelo cargado en RAM actualmente)"
  fi
else
  fail "Ollama no responde a 'ollama list'"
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
