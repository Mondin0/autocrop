"""Contract tests for V3-02 local Ollama (lfm3-vl) visual validation."""

from __future__ import annotations

import base64
import io
import json
import pathlib
import urllib.error
import zipfile

import pytest
import yaml
from PIL import Image

import app.runtime as runtime
import app.worker as worker
from app.archive import process_archive
from app.jobs import JobService, MemoryBlobStore, MemoryStateStore
from app.processor import process_folder, process_image
from app.validator import OllamaValidator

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


class _StubDetector:
    def __init__(self, boxes):
        self._boxes = list(boxes)

    def detect_people(self, image):
        return list(self._boxes)


class _StubValidator:
    def __init__(self, response=("aceptable", "ok"), *, exc: Exception | None = None):
        self.response = response
        self.exc = exc
        self.calls: list[tuple[tuple[int, int], tuple[int, int]]] = []

    def validate_crop(self, original: Image.Image, crop: Image.Image):
        self.calls.append((original.size, crop.size))
        if self.exc is not None:
            raise self.exc
        return self.response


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


# --- F1: Compose & .env.example ---------------------------------------------


def test_f1_compose_defines_ollama_service_and_worker_env():
    doc = yaml.safe_load((ROOT / "compose.yaml").read_text(encoding="utf-8"))
    services = doc["services"]
    assert "ollama" in services
    ollama = services["ollama"]
    assert ollama["image"] == "ollama/ollama:latest"
    assert not ollama.get("ports")
    assert ollama.get("network_mode") != "host"
    env = ollama.get("environment", {})
    assert str(env.get("OLLAMA_NO_CLOUD")) == "1"
    assert "ollama-data" in doc.get("volumes", {})
    assert any("ollama-data:/root/.ollama" in str(v) for v in ollama.get("volumes", []))
    assert ollama.get("healthcheck", {}).get("test")

    assert "ollama-pull" in services
    pull = services["ollama-pull"]
    assert pull["image"] == "ollama/ollama:latest"
    assert not pull.get("ports")
    assert pull.get("network_mode") != "host"
    assert pull.get("environment", {}).get("OLLAMA_HOST") == "http://ollama:11434"
    assert pull.get("depends_on", {}).get("ollama", {}).get("condition") == "service_healthy"
    assert pull.get("restart") == "on-failure"
    entry = " ".join(str(x) for x in (pull.get("entrypoint") or []))
    cmd = " ".join(str(x) for x in (pull.get("command") or []))
    boot = f"{entry} {cmd}"
    assert "pull" in boot
    assert "lfm3-vl" in boot

    worker_env = services["worker"].get("environment", {})
    assert "AUTOCROP_OLLAMA_URL" in worker_env
    assert "AUTOCROP_OLLAMA_MODEL" in worker_env
    assert "lfm3-vl" in str(worker_env["AUTOCROP_OLLAMA_MODEL"])


def test_f1_env_example_documents_ollama_vars():
    text = (ROOT / ".env.example").read_text(encoding="utf-8")
    for var in ("AUTOCROP_OLLAMA_URL=", "AUTOCROP_OLLAMA_MODEL=", "AUTOCROP_OLLAMA_TIMEOUT="):
        assert var in text, var
    assert "AUTOCROP_OLLAMA_MODEL=lfm3-vl" in text


# --- F2: OllamaValidator ----------------------------------------------------


def test_f2_ollama_validator_sends_resized_images_and_parses_verdicts(monkeypatch):
    captured: list[dict] = []

    def fake_urlopen(req, timeout=None):
        body = json.loads(req.data.decode("utf-8"))
        captured.append({"url": req.full_url, "timeout": timeout, "body": body})
        return _FakeHTTPResponse({
            "message": {
                "content": json.dumps({"resultado": "aceptable", "motivo": "encuadre limpio"})
            }
        })

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    validator = OllamaValidator("http://ollama:11434/", "lfm3-vl", timeout=12.5)
    orig = Image.new("RGB", (2400, 1600), (10, 20, 30))
    crop = Image.new("RGB", (1500, 1000), (40, 50, 60))

    verdict, reason = validator.validate_crop(orig, crop)
    assert verdict == "aceptable"
    assert reason == "encuadre limpio"
    assert len(captured) == 1
    req = captured[0]
    assert req["url"] == "http://ollama:11434/api/chat"
    assert req["timeout"] == 12.5
    body = req["body"]
    assert body["model"] == "lfm3-vl"
    assert body["stream"] is False
    assert body["think"] is False
    assert body["format"] == "json"
    assert body["options"]["temperature"] == 0
    assert body["options"]["num_predict"] == 80
    assert body["options"]["num_ctx"] == 1024
    images = body["messages"][0]["images"]
    assert len(images) == 2
    for encoded in images:
        decoded = Image.open(io.BytesIO(base64.b64decode(encoded)))
        assert max(decoded.size) <= 512


def test_f2_ollama_validator_single_viewfinder_image_when_crop_box_given(monkeypatch):
    captured: list[dict] = []

    def fake_urlopen(req, timeout=None):
        body = json.loads(req.data.decode("utf-8"))
        captured.append(body)
        return _FakeHTTPResponse({
            "message": {"content": json.dumps({"resultado": "aceptable"})}
        })

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    validator = OllamaValidator("http://ollama:11434", "lfm3-vl")
    orig = Image.new("RGB", (2000, 1000), (200, 200, 200))
    crop_box = (500, 200, 1500, 800)
    crop = orig.crop(crop_box)

    verdict, reason = validator.validate_crop(orig, crop, crop_box=crop_box)
    assert (verdict, reason) == ("aceptable", "")
    assert len(captured) == 1
    images = captured[0]["messages"][0]["images"]
    assert len(images) == 1
    decoded = Image.open(io.BytesIO(base64.b64decode(images[0])))
    assert max(decoded.size) <= 512
    # Center of crop remains bright; corner outside crop is darkened.
    cx, cy = decoded.width // 2, decoded.height // 2
    assert sum(decoded.getpixel((cx, cy))) > sum(decoded.getpixel((2, 2))) * 2


@pytest.mark.parametrize(
    ("raw_result", "raw_reason", "expected"),
    [
        ("revision", "corta\nal jugador\r\nderecho", ("revision", "corta al jugador derecho")),
        ("incierto", "  poca claridad  ", ("incierto", "poca claridad")),
        ("ACEPTABLE", "todo bien", ("aceptable", "todo bien")),
    ],
)
def test_f2_ollama_validator_normalizes_verdict_and_single_line_reason(
    monkeypatch, raw_result, raw_reason, expected
):
    def fake_urlopen(req, timeout=None):
        return _FakeHTTPResponse({
            "message": {
                "content": json.dumps({"resultado": raw_result, "motivo": raw_reason})
            }
        })

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    validator = OllamaValidator("http://ollama:11434", "lfm3-vl")
    img = Image.new("RGB", (400, 300), (0, 0, 0))
    assert validator.validate_crop(img, img) == expected


@pytest.mark.parametrize(
    "behavior",
    [
        lambda req, timeout=None: _FakeHTTPResponse({"message": {"content": "no es json"}}),
        lambda req, timeout=None: _FakeHTTPResponse({"message": {"content": json.dumps({"resultado": "desconocido"})}}),
        lambda req, timeout=None: _FakeHTTPResponse({"message": {"content": json.dumps({})}}),
        lambda req, timeout=None: (_ for _ in ()).throw(urllib.error.URLError("connection refused")),
        lambda req, timeout=None: (_ for _ in ()).throw(TimeoutError("timed out")),
    ],
)
def test_f2_ollama_validator_is_fail_safe_on_errors(monkeypatch, behavior):
    monkeypatch.setattr("urllib.request.urlopen", behavior)
    validator = OllamaValidator("http://ollama:11434", "lfm3-vl")
    img = Image.new("RGB", (400, 300), (0, 0, 0))
    verdict, reason = validator.validate_crop(img, img)
    assert verdict == "unavailable"
    assert "\n" not in reason


# --- F3: Processor integration ----------------------------------------------


def test_f3_processor_skips_validator_when_earlier_check_sends_to_review(tmp_path):
    in_dir = tmp_path / "in"
    out_dir = tmp_path / "out"
    review_dir = out_dir / "review"
    in_dir.mkdir()
    photo = in_dir / "empty.jpg"
    original_bytes = _make_jpg(photo)

    validator = _StubValidator(("aceptable", "ok"))
    status, detail = process_image(
        photo, out_dir, review_dir, _StubDetector([]), None, 0.15,
        validator=validator,
    )
    assert (status, detail) == ("review", "no_person")
    assert validator.calls == []
    assert (review_dir / "empty.jpg").read_bytes() == original_bytes


def test_f3_processor_saves_when_validator_approves(tmp_path):
    in_dir = tmp_path / "in"
    out_dir = tmp_path / "out"
    review_dir = out_dir / "review"
    in_dir.mkdir()
    photo = in_dir / "ok.jpg"
    _make_jpg(photo)

    validator = _StubValidator(("aceptable", "bien encuadrada"))
    status, detail = process_image(
        photo, out_dir, review_dir, _StubDetector([(100, 100, 300, 350)]), None, 0.15,
        validator=validator,
    )
    assert status == "saved"
    assert len(validator.calls) == 1
    assert (out_dir / "ok.jpg").is_file()
    assert not (review_dir / "ok.jpg").exists()


@pytest.mark.parametrize(
    ("response", "exc", "expected_reason"),
    [
        (("revision", "pelota cortada"), None, "vlm_rejected: pelota cortada"),
        (("revision", ""), None, "vlm_rejected"),
        (("incierto", "borde dudoso"), None, "vlm_uncertain: borde dudoso"),
        (("unavailable", "timeout"), None, "vlm_unavailable: timeout"),
        (("aceptable", "ok"), RuntimeError("boom"), "vlm_unavailable"),
    ],
)
def test_f3_processor_keeps_original_on_rejection_uncertainty_or_error(
    tmp_path, response, exc, expected_reason
):
    in_dir = tmp_path / "in"
    out_dir = tmp_path / "out"
    in_dir.mkdir()
    photo = in_dir / "action.jpg"
    original_bytes = _make_jpg(photo)

    validator = _StubValidator(response, exc=exc)
    summary = process_folder(
        in_dir, out_dir, _StubDetector([(100, 100, 300, 350)]), None, 0.15,
        validator=validator,
    )
    assert summary == {"processed": 1, "saved": 0, "review": 1, "skipped": 0}
    assert not (out_dir / "action.jpg").exists()
    assert (out_dir / "review" / "action.jpg").read_bytes() == original_bytes
    assert (out_dir / "review.log").read_text(encoding="utf-8") == f"action.jpg: {expected_reason}\n"


def test_f3_invalid_validator_rejected(tmp_path):
    in_dir = tmp_path / "in"
    out_dir = tmp_path / "out"
    in_dir.mkdir()
    photo = in_dir / "a.jpg"
    _make_jpg(photo)
    with pytest.raises(ValueError, match="validate_crop"):
        process_image(photo, out_dir, out_dir / "review", _StubDetector([]), None, 0.15,
                      validator=object())


# --- F4: Archive & HTML report ----------------------------------------------


def test_f4_archive_keeps_original_and_reports_vlm_reasons(tmp_path):
    in_zip = tmp_path / "in.zip"
    out_zip = tmp_path / "out.zip"
    orig_bytes = _make_jpg_bytes()
    with zipfile.ZipFile(in_zip, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("match.jpg", orig_bytes)

    validator = _StubValidator(("revision", "falta la pelota"))
    summary = process_archive(
        in_zip, out_zip, _StubDetector([(100, 100, 300, 350)]), None, 0.15,
        validator=validator,
    )
    assert summary == {"processed": 1, "saved": 0, "review": 1, "skipped": 0}
    with zipfile.ZipFile(out_zip) as zf:
        assert zf.read("match.jpg") == orig_bytes
        report = zf.read("reporte.html").decode("utf-8")
        assert "vlm_rejected: falta la pelota" in report
        for code in ("vlm_rejected", "vlm_uncertain", "vlm_unavailable"):
            assert f"<code>{code}</code>" in report


# --- F5: Runtime, Jobs & Worker wiring --------------------------------------


def test_f5_settings_and_build_validator():
    defaults = runtime.Settings.from_env({})
    assert defaults.ollama_url == ""
    assert defaults.ollama_model == "lfm3-vl"
    assert defaults.ollama_timeout == 60.0
    assert runtime.build_validator(defaults) is None

    custom = runtime.Settings.from_env({
        "AUTOCROP_OLLAMA_URL": "http://ollama:11434",
        "AUTOCROP_OLLAMA_MODEL": "lfm3-vl",
        "AUTOCROP_OLLAMA_TIMEOUT": "45",
        "AUTOCROP_OLLAMA_PARALLEL": "3",
    })
    validator = runtime.build_validator(custom)
    assert isinstance(validator, OllamaValidator)
    assert validator.base_url == "http://ollama:11434"
    assert validator.model == "lfm3-vl"
    assert validator.timeout == 45.0
    assert validator.concurrency == 3


def test_f6_parallel_vlm_writes_sorted_review_log(tmp_path):
    import threading
    import time

    in_dir = tmp_path / "in"
    out_dir = tmp_path / "out"
    in_dir.mkdir()
    _make_jpg(in_dir / "a.jpg", color=(10, 10, 10))
    _make_jpg(in_dir / "b.jpg", color=(20, 20, 20))
    _make_jpg(in_dir / "c.jpg", color=(30, 30, 30))

    active = 0
    peak = 0
    lock = threading.Lock()

    class _ConcurrentValidator:
        concurrency = 2

        def validate_crop(self, original, crop, *, crop_box=None):
            nonlocal active, peak
            assert crop_box is not None
            with lock:
                active += 1
                peak = max(peak, active)
            try:
                pixel = original.getpixel((0, 0))[0]
                if pixel < 15:
                    time.sleep(0.05)
                    return ("revision", "corte en a")
                if pixel < 25:
                    return ("aceptable", "")
                return ("revision", "corte en c")
            finally:
                with lock:
                    active -= 1

    summary = process_folder(
        in_dir, out_dir, _StubDetector([(100, 100, 300, 350)]), None, 0.15,
        validator=_ConcurrentValidator(),
    )
    assert summary == {"processed": 3, "saved": 1, "review": 2, "skipped": 0}
    assert peak >= 2
    assert (out_dir / "review.log").read_text(encoding="utf-8") == (
        "a.jpg: vlm_rejected: corte en a\n"
        "c.jpg: vlm_rejected: corte en c\n"
    )


def test_f6_trivial_crop_skips_validator(tmp_path):
    in_dir = tmp_path / "in"
    out_dir = tmp_path / "out"
    in_dir.mkdir()
    photo = in_dir / "full.jpg"
    _make_jpg(photo, size=(900, 600))

    validator = _StubValidator(("revision", "should not run"))
    # Subject spans almost the entire 3:2 frame -> crop covers ~100% (>= 95%).
    status, _detail = process_image(
        photo, out_dir, out_dir / "review",
        _StubDetector([(10, 10, 890, 590)]), None, 0.15,
        validator=validator,
    )
    assert status == "saved"
    assert validator.calls == []


def test_f6_ball_outside_crop_rejects_before_validator(tmp_path):
    in_dir = tmp_path / "in"
    out_dir = tmp_path / "out"
    in_dir.mkdir()
    photo = in_dir / "ball.jpg"
    original_bytes = _make_jpg(photo, size=(1200, 800))

    class _SceneDetector:
        def detect_people(self, image):
            return [(100.0, 200.0, 300.0, 500.0)]

        def detect_scene(self, image):
            # Ball just outside the crop to the right, close to the player.
            return ([(100.0, 200.0, 300.0, 500.0)], [(650.0, 350.0, 700.0, 400.0)])

    validator = _StubValidator(("aceptable", "ok"))
    status, detail = process_image(
        photo, out_dir, out_dir / "review", _SceneDetector(), None, 0.15,
        validator=validator,
    )
    assert (status, detail) == ("review", "ball_outside_crop")
    assert validator.calls == []
    assert (out_dir / "review" / "ball.jpg").read_bytes() == original_bytes


def test_f5_worker_and_job_service_propagate_validator(tmp_path):
    seen: list[object] = []

    def fake_process(in_path, out_path, detector=None, ratio=None, margin=0.15,
                     on_progress=None, validator=None):
        seen.append(validator)
        with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("a.jpg", b"ok")
        return {"processed": 1, "saved": 1, "review": 0, "skipped": 0}

    svc = JobService(MemoryStateStore(), MemoryBlobStore(), process_fn=fake_process)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("a.jpg", _make_jpg_bytes())
    svc.submit(buf.getvalue())

    sentinel = _StubValidator()
    assert worker.pump_once(svc, _StubDetector([]), validator=sentinel) is True
    assert seen == [sentinel]
