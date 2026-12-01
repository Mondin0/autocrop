#!/usr/bin/env bash
# Triage de solo lectura: estado de salida, OOM/restarts y errores recientes del stack.
# Uso:
#   ./scripts/triage.sh [LINEAS_DE_LOG]   # default: 200 lineas por servicio
set -euo pipefail

TAIL_LINES="${1:-200}"
if ! [[ "$TAIL_LINES" =~ ^[0-9]+$ ]] || (( TAIL_LINES < 1 )); then
  echo "Uso: $0 [LINEAS_DE_LOG]" >&2
  exit 2
fi

CONTAINERS=(
  autocrop-api
  autocrop-worker
  autocrop-frontend
  autocrop-ollama
  autocrop-ollama-pull
  autocrop-redis
  autocrop-rustfs
)

ERROR_REGEX='ERROR|CRITICAL|Traceback|Exception|FATAL|vlm_unavailable|timed out|\btimeout\b|Connection refused|HTTP Error|NoSuchBucket|\bOOM\b|failed|pull.*error| (404|500|502|503) '

printf 'Autocrop Triage — %s (ultimas %s lineas/servicio)\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$TAIL_LINES"
printf '============================================================\n'

printf '\n[1] Estado, ExitCode, OOMKilled y Restarts\n'
printf '  %-22s  %-10s  %-10s  %-4s  %-4s  %s\n' "CONTAINER" "STATUS" "HEALTH" "EXIT" "OOM" "RESTARTS"
for name in "${CONTAINERS[@]}"; do
  if ! docker inspect "$name" >/dev/null 2>&1; then
    printf '  %-22s  %-10s  %-10s  %-4s  %-4s  %s\n' "$name" "missing" "-" "-" "-" "-"
    continue
  fi
  line="$(docker inspect -f '{{.State.Status}}|{{if .State.Health}}{{.State.Health.Status}}{{else}}-{{end}}|{{.State.ExitCode}}|{{.State.OOMKilled}}|{{.RestartCount}}' "$name")"
  IFS='|' read -r st hl ex oom rs <<< "$line"
  printf '  %-22s  %-10s  %-10s  %-4s  %-4s  %s\n' "$name" "$st" "$hl" "$ex" "$oom" "$rs"
done

printf '\n[2] Errores / warnings recientes en logs\n'
for name in "${CONTAINERS[@]}"; do
  if ! docker inspect "$name" >/dev/null 2>&1; then
    continue
  fi
  matches="$(docker logs --tail "$TAIL_LINES" "$name" 2>&1 | grep -Ev 'level=INFO.*msg="server config"' | grep -Ei "$ERROR_REGEX" | tail -n 25 || true)"
  if [[ -n "$matches" ]]; then
    printf '\n--- %s ---\n' "$name"
    printf '%s\n' "$matches" | sed 's/^/  /'
  else
    printf '  %s: sin errores detectados en las ultimas %s lineas\n' "$name" "$TAIL_LINES"
  fi
done

printf '\n[3] Ultima salida de autocrop-ollama-pull\n'
if docker inspect autocrop-ollama-pull >/dev/null 2>&1; then
  docker logs --tail 20 autocrop-ollama-pull 2>&1 | sed 's/^/  /'
else
  printf '  (autocrop-ollama-pull no existe)\n'
fi
