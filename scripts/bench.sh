#!/usr/bin/env bash
# Benchmark y verificador determinista de inferencia/pipeline para Autocrop.
# No modifica originales ni escribe jobs en Redis/RustFS; limpia todos sus temporales.
#
# Uso:
#   ./scripts/bench.sh [opciones]
#
# Opciones:
#   --quick                  Modo rapido (8 fotos VLM, 4 fotos 24MP CPU)
#   --vlm-images N           Cantidad de fotos distintas para VLM (default: 16)
#   --cpu-images N           Cantidad de fotos 24MP para Pillow+YOLO (default: 6)
#   --max-vlm-s FLOAT        Falla (exit 1) si VLM s/img supera este umbral
#   --min-cache-n INT        Falla (exit 1) si cache_n < INT (default: 100; 0=omitir)
#   --expect-backend SUBSTR  Falla (exit 1) si el backend GGML no contiene SUBSTR
#   --json                   Imprime unicamente el reporte JSON en stdout
#   --save PATH              Guarda el reporte JSON en PATH
#   -h, --help               Muestra esta ayuda
set -euo pipefail

VLM_IMAGES=16
CPU_IMAGES=6
MAX_VLM_S=""
MIN_CACHE_N=100
EXPECT_BACKEND=""
JSON_ONLY=0
SAVE_PATH=""

usage() {
  sed -n '2,18p' "$0" | sed 's/^# \{0,1\}//'
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --quick)
      VLM_IMAGES=8
      CPU_IMAGES=4
      shift
      ;;
    --vlm-images)
      VLM_IMAGES="${2:-}"
      shift 2
      ;;
    --cpu-images)
      CPU_IMAGES="${2:-}"
      shift 2
      ;;
    --max-vlm-s)
      MAX_VLM_S="${2:-}"
      shift 2
      ;;
    --min-cache-n)
      MIN_CACHE_N="${2:-}"
      shift 2
      ;;
    --expect-backend)
      EXPECT_BACKEND="${2:-}"
      shift 2
      ;;
    --json)
      JSON_ONLY=1
      shift
      ;;
    --save)
      SAVE_PATH="${2:-}"
      shift 2
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "Opcion desconocida: $1" >&2
      usage >&2
      exit 2
      ;;
  esac
done

for num in "$VLM_IMAGES" "$CPU_IMAGES" "$MIN_CACHE_N"; do
  if ! [[ "$num" =~ ^[0-9]+$ ]]; then
    echo "Valor entero invalido: '$num'" >&2
    exit 2
  fi
done
if (( VLM_IMAGES < 1 || CPU_IMAGES < 1 )); then
  echo "--vlm-images y --cpu-images deben ser >= 1" >&2
  exit 2
fi
if [[ -n "$MAX_VLM_S" ]] && ! [[ "$MAX_VLM_S" =~ ^[0-9]+(\.[0-9]+)?$ ]]; then
  echo "--max-vlm-s debe ser numerico: '$MAX_VLM_S'" >&2
  exit 2
fi

for cname in autocrop-vlm autocrop-worker; do
  if ! docker inspect -f '{{.State.Status}}' "$cname" 2>/dev/null | grep -qx "running"; then
    echo "Error: el contenedor $cname no esta en ejecucion." >&2
    exit 1
  fi
done

# 1. Recolectar invariantes de runtime del contenedor autocrop-vlm y autocrop-worker
VLM_META_JSON="$(docker exec autocrop-vlm bash -c '
  pids=($(pgrep -x llama-server | sort -n))
  n_running=${#pids[@]}
  backend=""
  mmproj_f32=0
  cpusets=""
  ports=""
  healthy=0
  for pid in "${pids[@]}"; do
    if [[ -z "$backend" && -r "/proc/$pid/maps" ]]; then
      backend="$(grep -o "libggml-cpu-[^ ]*\.so" "/proc/$pid/maps" | sort -u | head -n 1 || true)"
    fi
    if [[ -r "/proc/$pid/cmdline" ]] && tr "\0" " " < "/proc/$pid/cmdline" | grep -q -- "-F32.gguf"; then
      mmproj_f32=1
    fi
    aff="$(taskset -pc "$pid" 2>/dev/null | awk -F": " "{print \$2}" || true)"
    cpusets="${cpusets:+$cpusets|}$aff"
    port="$(tr "\0" "\n" < "/proc/$pid/cmdline" | awk "/^--port$/{getline; print; exit}")"
    ports="${ports:+$ports,}$port"
    if [[ -n "$port" ]] && exec 3<>/dev/tcp/127.0.0.1/"$port" 2>/dev/null; then
      printf "GET /health HTTP/1.0\r\nHost: localhost\r\n\r\n" >&3
      if grep -q "200 OK" <&3; then healthy=$((healthy + 1)); fi
      exec 3>&-
    fi
  done
  printf "{\"running\":%d,\"healthy\":%d,\"backend\":\"%s\",\"mmproj_f32\":%s,\"cpusets\":\"%s\",\"ports\":\"%s\"}\n" \
    "$n_running" "$healthy" "$backend" "$([[ $mmproj_f32 -eq 1 ]] && echo true || echo false)" "$cpusets" "$ports"
')"

VLM_MEM_USAGE="$(docker stats --no-stream --format '{{.MemUsage}}' autocrop-vlm 2>/dev/null | awk '{print $1}' || echo "?")"
WORKER_TMP_INFO="$(docker exec autocrop-worker df -hT /tmp | awk 'NR==2{printf "%s %s", $2, $3}')"
WORKER_TMP_FS="${WORKER_TMP_INFO%% *}"
WORKER_TMP_SIZE="${WORKER_TMP_INFO##* }"
GIT_SHA="$(git -C "$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)" rev-parse --short HEAD 2>/dev/null || echo "unknown")"

# 2. Ejecutar benchmarks deterministas dentro de autocrop-worker (sin tocar Redis/RustFS)
REPORT_JSON="$(docker exec -i \
  -e BENCH_VLM_IMAGES="$VLM_IMAGES" \
  -e BENCH_CPU_IMAGES="$CPU_IMAGES" \
  -e BENCH_MAX_VLM_S="$MAX_VLM_S" \
  -e BENCH_MIN_CACHE_N="$MIN_CACHE_N" \
  -e BENCH_EXPECT_BACKEND="$EXPECT_BACKEND" \
  -e BENCH_VLM_META="$VLM_META_JSON" \
  -e BENCH_VLM_MEM="$VLM_MEM_USAGE" \
  -e BENCH_WORKER_TMP_FS="$WORKER_TMP_FS" \
  -e BENCH_WORKER_TMP_SIZE="$WORKER_TMP_SIZE" \
  -e BENCH_GIT_SHA="$GIT_SHA" \
  autocrop-worker python - <<'PY'
import concurrent.futures
import contextlib
import datetime
import io
import json
import os
import pathlib
import tempfile
import time
import urllib.request
import zipfile

import numpy as np
from PIL import Image, ImageDraw, ImageOps

from app.archive import process_archive
from app.cli import build_detector
from app.runtime import Settings, build_validator
from app.validator import LlamaServerValidator, _PROMPT_BOX, _render_viewfinder

vlm_images = int(os.environ["BENCH_VLM_IMAGES"])
cpu_images = int(os.environ["BENCH_CPU_IMAGES"])
max_vlm_s_raw = os.environ["BENCH_MAX_VLM_S"].strip()
max_vlm_s = float(max_vlm_s_raw) if max_vlm_s_raw else None
min_cache_n = int(os.environ["BENCH_MIN_CACHE_N"])
expect_backend = os.environ["BENCH_EXPECT_BACKEND"].strip()
vlm_meta = json.loads(os.environ["BENCH_VLM_META"])

cpusets = [c for c in vlm_meta["cpusets"].split("|") if c]
cpuset_disjoint = len(cpusets) == len(set(cpusets)) and len(cpusets) > 0

settings = Settings.from_env()
validator = build_validator(settings)
with contextlib.redirect_stdout(io.StringIO()):
    detector = build_detector()

# --- 1. CPU 24MP micro-benchmark (deterministic seed=42) ---
t_open, t_yolo, t_vf, t_save = [], [], [], []
crop_box_24 = (1200, 500, 4800, 2900)
with tempfile.TemporaryDirectory(prefix="autocrop-bench-cpu-") as td:
    td_path = pathlib.Path(td)
    rng = np.random.default_rng(42)
    base_arr = rng.integers(30, 220, size=(1000, 1500, 3), dtype=np.uint8)
    base_img = Image.fromarray(base_arr, mode="RGB").resize((6000, 4000), Image.Resampling.BILINEAR)
    jpeg_paths = []
    for i in range(cpu_images):
        p = td_path / f"cpu_{i:02d}.jpg"
        im = base_img.copy()
        d = ImageDraw.Draw(im)
        for k in range(3):
            x0 = 800 + k * 1400 + i * 25
            d.rectangle((x0, 900, x0 + 600, 3200), fill=(40 + k * 50, 90, 160))
        im.save(p, format="JPEG", quality=92)
        jpeg_paths.append(p)
    # Warmup YOLO once
    detector.detect_scene(base_img)
    for p in jpeg_paths:
        t0 = time.perf_counter()
        with Image.open(p) as h:
            im = ImageOps.exif_transpose(h)
            if im.mode != "RGB":
                im = im.convert("RGB")
            im.load()
        t_open.append((time.perf_counter() - t0) * 1000.0)

        t0 = time.perf_counter()
        detector.detect_scene(im)
        t_yolo.append((time.perf_counter() - t0) * 1000.0)

        t0 = time.perf_counter()
        _render_viewfinder(im, crop_box_24, 512)
        t_vf.append((time.perf_counter() - t0) * 1000.0)

        out_p = td_path / f"out_{p.name}"
        cropped = im.crop(crop_box_24)
        t0 = time.perf_counter()
        cropped.save(out_p, format="JPEG", quality=95)
        t_save.append((time.perf_counter() - t0) * 1000.0)

cpu_stats = {
    "images": cpu_images,
    "open_exif_rgb_ms": round(float(np.mean(t_open)), 1),
    "yolo11n_detect_scene_ms": round(float(np.mean(t_yolo)), 1),
    "render_viewfinder_512_ms": round(float(np.mean(t_vf)), 1),
    "jpeg_save_q95_ms": round(float(np.mean(t_save)), 1),
}
cpu_stats["total_cpu_ms"] = round(
    cpu_stats["open_exif_rgb_ms"]
    + cpu_stats["yolo11n_detect_scene_ms"]
    + cpu_stats["render_viewfinder_512_ms"]
    + cpu_stats["jpeg_save_q95_ms"],
    1,
)

# --- 2. VLM benchmark (zero warmup or cross-run image cache reuse) ---
run_salt = int(time.time_ns() % 100000)

def make_scene(i: int) -> Image.Image:
    s = i + run_salt
    img = Image.new("RGB", (1500, 1000), (45 + (s * 19) % 150, 115, 65 + (s * 23) % 100))
    d = ImageDraw.Draw(img)
    d.line((0, 700, 1500, 700), fill=(230, 230, 230), width=6)
    x = 360 + (s % 12) * 32
    d.ellipse((x + 60, 220, x + 140, 300), fill=(210, 170, 140))
    d.rectangle((x + 40, 300, x + 160, 560), fill=(20 + (s * 17) % 180, 60, 200))
    d.rectangle((x + 45, 560, x + 95, 780), fill=(240, 240, 240))
    d.rectangle((x + 105, 560, x + 155, 780), fill=(240, 240, 240))
    d.ellipse((x + 170, 730, x + 225, 785), fill=(245, 245, 245), outline=(20, 20, 20), width=3)
    return img

crop_box_vlm = (300, 120, 1150, 860)
concurrency = getattr(validator, "concurrency", 1) if validator is not None else 0
vlm_stats = {"enabled": validator is not None}
cache_probe = {"prompt_n": 0, "cache_n": 0, "eval_n": 0, "prompt_ms": 0.0}

if validator is not None:
    warm_imgs = [make_scene(i) for i in range(concurrency)]
    test_imgs = [make_scene(concurrency + 100 + i) for i in range(vlm_images)]
    # Warmup every replica once
    with concurrent.futures.ThreadPoolExecutor(max_workers=concurrency) as ex:
        list(ex.map(lambda im: validator.validate_crop(im, im.crop(crop_box_vlm), crop_box=crop_box_vlm), warm_imgs))

    # Direct cache probe on first LlamaServerValidator replica
    if isinstance(validator, LlamaServerValidator):
        probe_img = make_scene(9999)
        b64 = _render_viewfinder(probe_img, crop_box_vlm, 512)
        payload = {
            "temperature": 0,
            "max_tokens": 80,
            "response_format": {"type": "json_object"},
            "chat_template_kwargs": {"enable_thinking": False},
            "messages": [
                {"role": "system", "content": _PROMPT_BOX},
                {"role": "user", "content": [{"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}}]},
            ],
        }
        req = urllib.request.Request(
            f"{validator.base_urls[0]}/v1/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=60) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        t = data.get("timings", {})
        cache_probe = {
            "prompt_n": int(t.get("prompt_n", 0)),
            "cache_n": int(t.get("cache_n", 0)),
            "eval_n": int(t.get("predicted_n", 0)),
            "prompt_ms": round(float(t.get("prompt_ms", 0.0)), 1),
        }

    # Timed batch of distinct images
    t0 = time.perf_counter()
    with concurrent.futures.ThreadPoolExecutor(max_workers=concurrency) as ex:
        verdicts = list(ex.map(lambda im: validator.validate_crop(im, im.crop(crop_box_vlm), crop_box=crop_box_vlm), test_imgs))
    wall = time.perf_counter() - t0
    counts: dict[str, int] = {}
    for v, _ in verdicts:
        counts[v] = counts.get(v, 0) + 1
    vlm_stats.update({
        "images": vlm_images,
        "wall_s": round(wall, 2),
        "sec_per_img": round(wall / vlm_images, 2),
        "img_per_sec": round(vlm_images / wall, 2),
        "unavailable_count": counts.get("unavailable", 0),
        "verdicts": counts,
        "cache_probe": cache_probe,
    })

# --- 3. E2E process_archive + fail-safe oracle ---
class _StubDet:
    def detect_people(self, im):
        return [(400.0, 200.0, 750.0, 780.0)]

e2e_n = max(1, concurrency)
with tempfile.TemporaryDirectory(prefix="autocrop-bench-e2e-") as td:
    td_path = pathlib.Path(td)
    in_zip = td_path / "in.zip"
    out_zip = td_path / "out.zip"
    with zipfile.ZipFile(in_zip, "w", zipfile.ZIP_STORED) as zf:
        for i in range(e2e_n):
            buf = io.BytesIO()
            make_scene(500 + i).save(buf, format="JPEG", quality=92)
            zf.writestr(f"e2e_{i:02d}.jpg", buf.getvalue())
    t0 = time.perf_counter()
    with contextlib.redirect_stdout(io.StringIO()):
        arc_summary = process_archive(in_zip, out_zip, _StubDet(), None, 0.15, validator=validator)
    arc_wall = time.perf_counter() - t0
    with zipfile.ZipFile(out_zip) as zf:
        has_report = "reporte.html" in zf.namelist()

    # Fail-safe check against closed port
    fs_in = td_path / "fs_in.zip"
    fs_out = td_path / "fs_out.zip"
    buf = io.BytesIO()
    make_scene(777).save(buf, format="JPEG", quality=92)
    orig_bytes = buf.getvalue()
    with zipfile.ZipFile(fs_in, "w", zipfile.ZIP_STORED) as zf:
        zf.writestr("orig.jpg", orig_bytes)
    bad_val = LlamaServerValidator(["http://vlm:19999"], timeout=2.0)
    with contextlib.redirect_stdout(io.StringIO()):
        fs_summary = process_archive(fs_in, fs_out, _StubDet(), None, 0.15, validator=bad_val)
    with zipfile.ZipFile(fs_out) as zf:
        fs_exact = zf.read("orig.jpg") == orig_bytes
        fs_logged = "vlm_unavailable" in zf.read("reporte.html").decode("utf-8")

e2e_stats = {
    "images": e2e_n,
    "wall_s": round(arc_wall, 2),
    "sec_per_img": round(arc_wall / e2e_n, 2),
    "summary": arc_summary,
    "has_report_html": has_report,
    "fail_safe_exact_bytes": fs_exact and fs_summary["review"] == 1 and fs_summary["saved"] == 0,
    "fail_safe_logged_unavailable": fs_logged,
}

# --- 4. Deterministic pass/fail gates ---
failures: list[str] = []
if vlm_meta["running"] == 0 or vlm_meta["healthy"] != vlm_meta["running"]:
    failures.append(f"vlm replicas unhealthy: {vlm_meta['healthy']}/{vlm_meta['running']}")
if not cpuset_disjoint:
    failures.append(f"vlm cpusets not disjoint: {cpusets}")
if not vlm_meta["mmproj_f32"]:
    failures.append("vlm is not using lossless F32 mmproj")
if expect_backend and expect_backend not in vlm_meta["backend"]:
    failures.append(f"expected backend containing {expect_backend!r}, got {vlm_meta['backend']!r}")
if os.environ["BENCH_WORKER_TMP_FS"] != "tmpfs":
    failures.append(f"worker /tmp is {os.environ['BENCH_WORKER_TMP_FS']!r}, expected 'tmpfs'")
if validator is None:
    failures.append("validator is None (VLM disabled in worker)")
else:
    if vlm_stats["unavailable_count"] > 0:
        failures.append(f"vlm returned unavailable {vlm_stats['unavailable_count']} time(s)")
    if max_vlm_s is not None and vlm_stats["sec_per_img"] > max_vlm_s:
        failures.append(f"vlm sec_per_img {vlm_stats['sec_per_img']}s > max {max_vlm_s}s")
    if min_cache_n > 0 and isinstance(validator, LlamaServerValidator) and cache_probe["cache_n"] < min_cache_n:
        failures.append(f"prefix cache_n {cache_probe['cache_n']} < min {min_cache_n}")
if not e2e_stats["has_report_html"]:
    failures.append("e2e archive missing reporte.html")
if not e2e_stats["fail_safe_exact_bytes"] or not e2e_stats["fail_safe_logged_unavailable"]:
    failures.append("fail-safe check failed")

report = {
    "timestamp_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    "git_sha": os.environ["BENCH_GIT_SHA"],
    "runtime": {
        "vlm_replicas_running": vlm_meta["running"],
        "vlm_replicas_healthy": vlm_meta["healthy"],
        "vlm_backend": vlm_meta["backend"],
        "vlm_mmproj_f32": vlm_meta["mmproj_f32"],
        "vlm_cpusets": cpusets,
        "vlm_cpuset_disjoint": cpuset_disjoint,
        "vlm_mem": os.environ["BENCH_VLM_MEM"],
        "worker_tmp_fs": os.environ["BENCH_WORKER_TMP_FS"],
        "worker_tmp_size": os.environ["BENCH_WORKER_TMP_SIZE"],
        "validator_class": type(validator).__name__ if validator is not None else None,
        "validator_concurrency": concurrency,
    },
    "cpu_24mp": cpu_stats,
    "vlm": vlm_stats,
    "e2e": e2e_stats,
    "passed": len(failures) == 0,
    "failures": failures,
}
print(json.dumps(report, indent=2, ensure_ascii=False))
PY
)"

if [[ -n "$SAVE_PATH" ]]; then
  printf '%s\n' "$REPORT_JSON" > "$SAVE_PATH"
fi

if (( JSON_ONLY == 1 )); then
  printf '%s\n' "$REPORT_JSON"
else
  python3 - "$REPORT_JSON" <<'PY'
import json, sys
r = json.loads(sys.argv[1])
rt = r["runtime"]
cpu = r["cpu_24mp"]
vlm = r["vlm"]
e2e = r["e2e"]

print(f"Autocrop Benchmark — {r['timestamp_utc']} (git {r['git_sha']})")
print("=" * 64)
print("[1] Invariantes de hardware y runtime")
print(f"  VLM replicas : {rt['vlm_replicas_healthy']}/{rt['vlm_replicas_running']} healthy | mem={rt['vlm_mem']}")
print(f"  VLM backend  : {rt['vlm_backend']} | mmproj_F32={rt['vlm_mmproj_f32']} | disjoint_cpuset={rt['vlm_cpuset_disjoint']}")
print(f"  Worker /tmp  : {rt['worker_tmp_fs']} ({rt['worker_tmp_size']}) | validator={rt['validator_class']} (x{rt['validator_concurrency']})")

print(f"\n[2] Pipeline CPU 24MP (N={cpu['images']}, semilla fija)")
print(f"  open+exif+rgb : {cpu['open_exif_rgb_ms']:6.1f} ms/img")
print(f"  yolo11n       : {cpu['yolo11n_detect_scene_ms']:6.1f} ms/img")
print(f"  viewfinder512 : {cpu['render_viewfinder_512_ms']:6.1f} ms/img")
print(f"  save_jpeg_q95 : {cpu['jpeg_save_q95_ms']:6.1f} ms/img")
print(f"  TOTAL CPU     : {cpu['total_cpu_ms']:6.1f} ms/img")

if vlm.get("enabled"):
    cp = vlm["cache_probe"]
    print(f"\n[3] Inferencia VLM (N={vlm['images']} imagenes distintas, sin warmup reuse)")
    print(f"  Prefix cache  : cache_n={cp['cache_n']} | prompt_n={cp['prompt_n']} | eval_n={cp['eval_n']}")
    print(f"  Throughput    : {vlm['sec_per_img']:.2f} s/img ({vlm['img_per_sec']:.2f} img/s) | wall={vlm['wall_s']:.2f}s")
    print(f"  Veredictos    : {vlm['verdicts']} (unavailable={vlm['unavailable_count']})")

print(f"\n[4] End-to-end process_archive + fail-safe (N={e2e['images']})")
print(f"  Archive ZIP   : {e2e['sec_per_img']:.2f} s/img | wall={e2e['wall_s']:.2f}s | {e2e['summary']}")
print(f"  Fail-safe     : exact_bytes={e2e['fail_safe_exact_bytes']} | logged_unavailable={e2e['fail_safe_logged_unavailable']}")

print("\n[5] Resultado")
if r["passed"]:
    print("  PASS (todas las invariantes y umbrales verificados)")
else:
    print("  FAIL:")
    for f in r["failures"]:
        print(f"    - {f}")
PY
fi

if printf '%s\n' "$REPORT_JSON" | grep -q '"passed": true'; then
  exit 0
else
  exit 1
fi
