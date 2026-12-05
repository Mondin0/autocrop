"""Contract tests for V3-03 CPU inference acceleration without quality loss."""

from __future__ import annotations

import base64
import concurrent.futures
import io
import json
import pathlib
import subprocess
import threading
import time
import urllib.error
import zipfile

import pytest
import yaml
from PIL import Image

import app.processor as processor
import app.runtime as runtime
import app.validator as validator_mod
from app.archive import process_archive
from app.processor import process_folder
from app.validator import LlamaServerValidator, OllamaValidator

ROOT = pathlib.Path(__file__).resolve().parent.parent


def _make_jpg(path: pathlib.Path, size=(800, 600), color=(30, 120, 200)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, format="JPEG", quality=92)
    data = buf.getvalue()
    path.write_bytes(data)
    return data


def _make_jpg_bytes(size=(800, 600), color=(30, 120, 200)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, format="JPEG", quality=92)
    return buf.getvalue()


class _FakeHTTPResponse:
    def __init__(self, payload: dict | str, status: int = 200):
        raw = payload if isinstance(payload, str) else json.dumps(payload)
        self._data = raw.encode("utf-8")
        self.status = status

    def read(self) -> bytes:
        return self._data

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class _StubDetector:
    def __init__(self, boxes):
        self._boxes = list(boxes)

    def detect_people(self, image):
        return list(self._boxes)


class _StubValidator:
    def __init__(self, response=("aceptable", "ok")):
        self.response = response
        self.calls = 0

    def validate_crop(self, original, crop, *, crop_box=None):
        self.calls += 1
        return self.response


# --- F1: Compose vlm service, worker tmpfs & .env.example -------------------


def test_f1_compose_defines_accelerated_vlm_service_and_worker_tmpfs():
    doc = yaml.safe_load((ROOT / "compose.yaml").read_text(encoding="utf-8"))
    services = doc["services"]
    assert "vlm" in services
    assert "ollama" not in services
    assert "ollama-pull" not in services

    vlm = services["vlm"]
    assert vlm["image"] == "ollama/ollama:latest"
    assert not vlm.get("ports")
    assert vlm.get("network_mode") != "host"
    env = vlm.get("environment", {})
    assert str(env.get("OLLAMA_NO_CLOUD")) == "1"
    assert "AUTOCROP_VLM_REPLICAS" in env
    assert "AUTOCROP_VLM_AVX2" in env
    assert "ollama-data" in doc.get("volumes", {})
    assert any("ollama-data:/root/.ollama" in str(v) for v in vlm.get("volumes", []))
    assert vlm.get("healthcheck", {}).get("test")

    boot = " ".join(str(x) for x in (vlm.get("entrypoint") or [])) + " " + " ".join(
        str(x) for x in (vlm.get("command") or [])
    )
    assert "llama-quantize" in boot
    assert "F32" in boot
    assert "llama-server" in boot
    assert "taskset" in boot
    assert "skylakex" in boot

    worker = services["worker"]
    worker_env = worker.get("environment", {})
    assert "AUTOCROP_VLM_URLS" in worker_env
    assert "http://vlm:8081" in str(worker_env["AUTOCROP_VLM_URLS"])
    tmpfs = worker.get("tmpfs") or []
    assert any("/tmp" in str(entry) for entry in tmpfs)


def test_f1_env_example_documents_vlm_acceleration_vars():
    text = (ROOT / ".env.example").read_text(encoding="utf-8")
    for var in (
        "AUTOCROP_VLM_URLS=",
        "AUTOCROP_VLM_REPLICAS=",
        "AUTOCROP_VLM_AVX2=",
        "AUTOCROP_WORKER_TMPFS_SIZE=",
    ):
        assert var in text, var


# --- F2: LlamaServerValidator -----------------------------------------------


def test_f2_llama_validator_rejects_empty_urls():
    with pytest.raises(ValueError):
        LlamaServerValidator([])
    with pytest.raises(ValueError):
        LlamaServerValidator(["  ", ""])


def test_f2_llama_validator_sends_system_prompt_and_viewfinder_image(monkeypatch):
    captured: list[dict] = []

    def fake_urlopen(req, timeout=None):
        body = json.loads(req.data.decode("utf-8"))
        captured.append({"url": req.full_url, "timeout": timeout, "body": body})
        return _FakeHTTPResponse({
            "choices": [
                {"message": {"content": json.dumps({"resultado": "aceptable"})}}
            ]
        })

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    val = LlamaServerValidator(["http://vlm:8081/", "http://vlm:8082"], timeout=15.0)
    assert val.concurrency == 2
    assert val.base_urls == ("http://vlm:8081", "http://vlm:8082")

    orig = Image.new("RGB", (2400, 1600), (180, 180, 180))
    crop_box = (600, 300, 1800, 1300)
    verdict, reason = val.validate_crop(orig, orig.crop(crop_box), crop_box=crop_box)
    assert (verdict, reason) == ("aceptable", "")
    assert len(captured) == 1
    req = captured[0]
    assert req["url"].endswith("/v1/chat/completions")
    assert req["timeout"] == 15.0
    body = req["body"]
    assert body["temperature"] == 0
    assert body["max_tokens"] == 80
    assert body["response_format"] == {"type": "json_object"}
    assert body["chat_template_kwargs"] == {"enable_thinking": False}
    msgs = body["messages"]
    assert len(msgs) == 2
    assert msgs[0]["role"] == "system"
    assert "recuadro amarillo" in msgs[0]["content"]
    assert msgs[1]["role"] == "user"
    parts = msgs[1]["content"]
    assert len(parts) == 1
    assert parts[0]["type"] == "image_url"
    data_url = parts[0]["image_url"]["url"]
    assert data_url.startswith("data:image/jpeg;base64,")
    decoded = Image.open(io.BytesIO(base64.b64decode(data_url.split(",", 1)[1])))
    assert max(decoded.size) <= 512


def test_f2_llama_validator_pair_mode_when_no_crop_box(monkeypatch):
    captured: list[dict] = []

    def fake_urlopen(req, timeout=None):
        captured.append(json.loads(req.data.decode("utf-8")))
        return _FakeHTTPResponse({
            "choices": [
                {
                    "message": {
                        "content": json.dumps({
                            "resultado": "revision",
                            "motivo": "corta\nla pelota",
                        })
                    }
                }
            ]
        })

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    val = LlamaServerValidator(["http://vlm:8081"])
    orig = Image.new("RGB", (1200, 800), (20, 40, 60))
    crop = Image.new("RGB", (600, 400), (20, 40, 60))
    verdict, reason = val.validate_crop(orig, crop)
    assert (verdict, reason) == ("revision", "corta la pelota")
    msgs = captured[0]["messages"]
    assert msgs[0]["role"] == "system"
    assert "Primera imagen" in msgs[0]["content"]
    assert len(msgs[1]["content"]) == 2


def test_f2_llama_validator_leases_one_request_per_replica_slot(monkeypatch):
    urls = [f"http://vlm:808{i}" for i in range(1, 5)]
    in_flight: dict[str, int] = {u: 0 for u in urls}
    max_per_url: dict[str, int] = {u: 0 for u in urls}
    seen_urls: set[str] = set()
    lock = threading.Lock()

    def fake_urlopen(req, timeout=None):
        base = req.full_url.removesuffix("/v1/chat/completions")
        with lock:
            in_flight[base] += 1
            max_per_url[base] = max(max_per_url[base], in_flight[base])
            seen_urls.add(base)
        time.sleep(0.03)
        with lock:
            in_flight[base] -= 1
        return _FakeHTTPResponse({
            "choices": [{"message": {"content": json.dumps({"resultado": "aceptable"})}}]
        })

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    val = LlamaServerValidator(urls)
    img = Image.new("RGB", (400, 300), (10, 20, 30))

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda _: val.validate_crop(img, img, crop_box=(0, 0, 200, 200)), range(12)))

    assert all(r == ("aceptable", "") for r in results)
    assert seen_urls == set(urls)
    assert all(m == 1 for m in max_per_url.values()), max_per_url


@pytest.mark.parametrize(
    "behavior",
    [
        lambda req, timeout=None: _FakeHTTPResponse({"choices": [{"message": {"content": "bad json"}}]}),
        lambda req, timeout=None: _FakeHTTPResponse({"choices": [{"message": {"content": json.dumps({"resultado": "otro"})}}]}),
        lambda req, timeout=None: _FakeHTTPResponse({"choices": []}),
        lambda req, timeout=None: (_ for _ in ()).throw(urllib.error.URLError("refused")),
        lambda req, timeout=None: (_ for _ in ()).throw(TimeoutError("timed out")),
    ],
)
def test_f2_llama_validator_fail_safe_and_releases_slot(monkeypatch, behavior):
    monkeypatch.setattr("urllib.request.urlopen", behavior)
    val = LlamaServerValidator(["http://vlm:8081"])
    img = Image.new("RGB", (400, 300), (0, 0, 0))
    for _ in range(2):
        verdict, reason = val.validate_crop(img, img, crop_box=(0, 0, 200, 200))
        assert verdict == "unavailable"
        assert "\n" not in reason


# --- F3: Settings & build_validator precedence ------------------------------


def test_f3_settings_and_build_validator_precedence():
    both = runtime.Settings.from_env({
        "AUTOCROP_VLM_URLS": " http://vlm:8081 , http://vlm:8082 , ",
        "AUTOCROP_OLLAMA_URL": "http://ollama:11434",
        "AUTOCROP_OLLAMA_TIMEOUT": "42",
    })
    assert both.vlm_urls == ("http://vlm:8081", "http://vlm:8082")
    val = runtime.build_validator(both)
    assert isinstance(val, LlamaServerValidator)
    assert val.base_urls == ("http://vlm:8081", "http://vlm:8082")
    assert val.timeout == 42.0
    assert val.concurrency == 2

    fallback = runtime.Settings.from_env({
        "AUTOCROP_VLM_URLS": "",
        "AUTOCROP_OLLAMA_URL": "http://ollama:11434",
    })
    assert fallback.vlm_urls == ()
    assert isinstance(runtime.build_validator(fallback), OllamaValidator)

    disabled = runtime.Settings.from_env({
        "AUTOCROP_VLM_URLS": "",
        "AUTOCROP_OLLAMA_URL": "",
    })
    assert runtime.build_validator(disabled) is None


# --- F4: Skip redundant .convert("RGB") on RGB images -----------------------


def test_f4_skips_redundant_rgb_convert_and_keeps_non_rgb_working(tmp_path, monkeypatch):
    convert_calls: list[str] = []
    real_convert = Image.Image.convert

    def spy_convert(self, mode=None, *args, **kwargs):
        if mode == "RGB":
            convert_calls.append(self.mode)
        return real_convert(self, mode, *args, **kwargs)

    monkeypatch.setattr(Image.Image, "convert", spy_convert)

    rgb = Image.new("RGB", (1000, 600), (100, 120, 140))
    _ = validator_mod._render_viewfinder(rgb, (100, 100, 700, 500), 512)
    _ = validator_mod._encode_image(rgb, 512)
    assert convert_calls == []

    in_dir = tmp_path / "in"
    out_dir = tmp_path / "out"
    in_dir.mkdir()
    _make_jpg(in_dir / "rgb.jpg", size=(800, 600))
    summary = process_folder(
        in_dir, out_dir, _StubDetector([(100, 100, 300, 350)]), None, 0.15
    )
    assert summary["saved"] == 1
    assert convert_calls == []

    # Non-RGB image still converts cleanly to RGB.
    gray = Image.new("L", (800, 600), 128)
    gray_b64 = validator_mod._render_viewfinder(gray, (100, 100, 500, 500), 512)
    decoded = Image.open(io.BytesIO(base64.b64decode(gray_b64)))
    assert decoded.mode == "RGB"
    assert convert_calls == ["L"]


# --- F5: copy_review=False in process_folder & process_archive --------------


def test_f5_copy_review_false_skips_disk_copy_and_archive_preserves_originals(tmp_path):
    in_dir = tmp_path / "in"
    out_dir = tmp_path / "out"
    in_dir.mkdir()
    _make_jpg(in_dir / "empty.jpg")
    _make_jpg(in_dir / "vlm_bad.jpg")

    class _Det:
        def detect_people(self, img):
            return [] if img.width == 800 else [(100, 100, 300, 350)]

    _make_jpg(in_dir / "vlm_bad.jpg", size=(900, 600))
    val = _StubValidator(("revision", "corte"))
    summary = process_folder(
        in_dir, out_dir, _Det(), None, 0.15, validator=val, copy_review=False
    )
    assert summary == {"processed": 2, "saved": 0, "review": 2, "skipped": 0}
    assert not (out_dir / "review" / "empty.jpg").exists()
    assert not (out_dir / "review" / "vlm_bad.jpg").exists()
    log_text = (out_dir / "review.log").read_text(encoding="utf-8")
    assert "empty.jpg: no_person\n" in log_text
    assert "vlm_bad.jpg: vlm_rejected: corte\n" in log_text

    # process_archive passes copy_review=False and still ships byte-exact originals.
    in_zip = tmp_path / "in.zip"
    out_zip = tmp_path / "out.zip"
    orig_bytes = _make_jpg_bytes(size=(900, 600))
    with zipfile.ZipFile(in_zip, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("shot.jpg", orig_bytes)

    seen_copy_review: list[object] = []
    real_pf = processor.process_folder

    def spy_pf(*args, **kwargs):
        seen_copy_review.append(kwargs.get("copy_review"))
        return real_pf(*args, **kwargs)

    import app.archive as archive_mod
    orig_ref = archive_mod.process_folder
    archive_mod.process_folder = spy_pf
    try:
        arc_summary = process_archive(
            in_zip, out_zip, _StubDetector([(100, 100, 300, 350)]), None, 0.15,
            validator=_StubValidator(("revision", "pelota fuera")),
        )
    finally:
        archive_mod.process_folder = orig_ref

    assert seen_copy_review == [False]
    assert arc_summary == {"processed": 1, "saved": 0, "review": 1, "skipped": 0}
    with zipfile.ZipFile(out_zip) as zf:
        assert zf.read("shot.jpg") == orig_bytes
        assert "vlm_rejected: pelota fuera" in zf.read("reporte.html").decode("utf-8")


# --- F6: Operational scripts updated for autocrop-vlm -----------------------


def test_f6_ops_scripts_monitor_vlm_and_have_valid_syntax():
    for name in ("health.sh", "monitor.sh", "triage.sh", "bench.sh"):
        script = ROOT / "scripts" / name
        text = script.read_text(encoding="utf-8")
        assert "autocrop-vlm" in text, name
        proc = subprocess.run(["bash", "-n", str(script)], capture_output=True, text=True)
        assert proc.returncode == 0, (name, proc.stderr)
    help_proc = subprocess.run(
        [str(ROOT / "scripts" / "bench.sh"), "--help"], capture_output=True, text=True
    )
    assert help_proc.returncode == 0
    assert "--max-vlm-s" in help_proc.stdout
    assert "--json" in help_proc.stdout
