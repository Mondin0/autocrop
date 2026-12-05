#!/usr/bin/env bash
# Monitor de solo lectura de cola Redis, jobs activos, recursos y progreso del worker.
# Uso:
#   ./scripts/monitor.sh            # una lectura
#   ./scripts/monitor.sh --watch 5  # refresca cada 5 segundos
set -euo pipefail

WATCH_INTERVAL=0
if [[ "${1:-}" == "--watch" ]]; then
  WATCH_INTERVAL="${2:-5}"
  if ! [[ "$WATCH_INTERVAL" =~ ^[0-9]+$ ]] || (( WATCH_INTERVAL < 1 )); then
    echo "Uso: $0 [--watch SEGUNDOS]" >&2
    exit 2
  fi
elif [[ -n "${1:-}" ]]; then
  echo "Uso: $0 [--watch SEGUNDOS]" >&2
  exit 2
fi

render_once() {
  printf 'Autocrop Monitor — %s\n' "$(date '+%Y-%m-%d %H:%M:%S')"
  printf '============================================================\n'

  printf '\n[1] Cola y jobs en Redis\n'
  if docker exec autocrop-redis redis-cli ping >/dev/null 2>&1; then
    q_len="$(docker exec autocrop-redis redis-cli LLEN jobs:queue 2>/dev/null || echo 0)"
    a_len="$(docker exec autocrop-redis redis-cli LLEN jobs:active 2>/dev/null || echo 0)"
    printf '  En cola (jobs:queue): %s | Activos/claims (jobs:active): %s\n' "$q_len" "$a_len"

    ids="$(docker exec autocrop-redis redis-cli SMEMBERS jobs:ids 2>/dev/null | tr -d '\r' | sort || true)"
    if [[ -z "$ids" ]]; then
      printf '  (sin jobs registrados)\n'
    else
      printf '  %-36s  %-10s  %-9s  %-5s  %-6s  %s\n' "JOB_ID" "STATUS" "PROGRESO" "SAVED" "REVIEW" "CURRENT / ERROR"
      while IFS= read -r jid; do
        [[ -z "$jid" ]] && continue
        status="$(docker exec autocrop-redis redis-cli HGET "jobs:state:$jid" status 2>/dev/null | tr -d '\r' || true)"
        processed="$(docker exec autocrop-redis redis-cli HGET "jobs:state:$jid" processed 2>/dev/null | tr -d '\r' || echo 0)"
        total="$(docker exec autocrop-redis redis-cli HGET "jobs:state:$jid" total 2>/dev/null | tr -d '\r' || echo 0)"
        saved="$(docker exec autocrop-redis redis-cli HGET "jobs:state:$jid" saved 2>/dev/null | tr -d '\r' || echo 0)"
        review="$(docker exec autocrop-redis redis-cli HGET "jobs:state:$jid" review 2>/dev/null | tr -d '\r' || echo 0)"
        current="$(docker exec autocrop-redis redis-cli HGET "jobs:state:$jid" current 2>/dev/null | tr -d '\r' || true)"
        err="$(docker exec autocrop-redis redis-cli HGET "jobs:state:$jid" error 2>/dev/null | tr -d '\r' || true)"
        detail="${err:-$current}"
        printf '  %-36s  %-10s  %4s/%-4s  %-5s  %-6s  %s\n' \
          "$jid" "${status:-?}" "${processed:-0}" "${total:-0}" "${saved:-0}" "${review:-0}" "${detail:--}"
      done <<< "$ids"
    fi
  else
    printf '  [FAIL] autocrop-redis no responde\n'
  fi

  printf '\n[2] Recursos de contenedores (CPU / RAM)\n'
  running="$(docker ps --filter 'name=^autocrop-' --format '{{.Names}}' | sort || true)"
  if [[ -n "$running" ]]; then
    # shellcheck disable=SC2086
    docker stats --no-stream --format '  {{.Name}}\tCPU={{.CPUPerc}}\tMEM={{.MemUsage}} ({{.MemPerc}})' $running
  else
    printf '  (ningun contenedor autocrop-* en ejecucion)\n'
  fi

  printf '\n[3] Replicas VLM activas (autocrop-vlm)\n'
  if docker inspect autocrop-vlm >/dev/null 2>&1; then
    docker exec autocrop-vlm bash -c 'ps -eo pid,comm,pcpu,pmem,args | awk '\''$2=="llama-server"{port=""; for(i=1;i<=NF;i++) if($i=="--port"){port=$(i+1)} printf "  pid=%-6s port=:%-5s CPU=%-5s MEM=%s%%\n", $1, port, $3, $4}'\''' 2>/dev/null || printf '  (sin procesos llama-server activos)\n'
  else
    printf '  (autocrop-vlm no disponible)\n'
  fi

  printf '\n[4] Ultimas lineas del worker\n'
  if docker inspect autocrop-worker >/dev/null 2>&1; then
    docker logs --tail 8 autocrop-worker 2>&1 | sed 's/^/  /'
  else
    printf '  (autocrop-worker no existe)\n'
  fi
}

if (( WATCH_INTERVAL > 0 )); then
  while true; do
    clear 2>/dev/null || printf '\033c'
    render_once
    sleep "$WATCH_INTERVAL"
  done
else
  render_once
fi
