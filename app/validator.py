"""Synchronous local visual validator backed by Ollama (stage V3-02)."""

from __future__ import annotations

import base64
import io
import json
import urllib.error
import urllib.request

from PIL import Image, ImageDraw, ImageEnhance

DEFAULT_MODEL = "lfm3-vl"
DEFAULT_TIMEOUT = 60.0
DEFAULT_CONCURRENCY = 2
MAX_IMAGE_SIDE = 512
_MAX_REASON_CHARS = 200
_NUM_PREDICT = 80
_NUM_CTX = 1024
_OUTSIDE_BRIGHTNESS = 0.35
_FRAME_COLOR = (255, 230, 0)
_FRAME_WIDTH = 3
_VALID_VERDICTS = frozenset({"aceptable", "revision", "incierto"})

_PROMPT_BOX = (
    "El recuadro amarillo muestra el recorte propuesto sobre la foto original "
    "(lo sombreado queda fuera). ¿El recorte conserva la acción y personas "
    "importantes sin cortes problemáticos ni pérdida de una pelota relevante? "
    "No supongas que siempre hay pelota. Responde solo JSON: si es bueno, "
    '{"resultado":"aceptable"}; si hay problema o duda, '
    '{"resultado":"revision"|"incierto","motivo":"frase breve en español"}.'
)

_PROMPT_PAIR = (
    "Primera imagen: foto original. Segunda: recorte. ¿El recorte conserva la "
    "acción y personas importantes sin cortes problemáticos ni pérdida de una "
    "pelota relevante? No supongas que siempre hay pelota. Responde solo JSON: "
    'si es bueno, {"resultado":"aceptable"}; si hay problema o duda, '
    '{"resultado":"revision"|"incierto","motivo":"frase breve en español"}.'
)


def _clean_reason(value: object) -> str:
    if value is None:
        return ""
    text = " ".join(str(value).split())
    return text[:_MAX_REASON_CHARS]


def _encode_jpeg(rgb: Image.Image) -> str:
    buf = io.BytesIO()
    rgb.save(buf, format="JPEG", quality=85)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _encode_image(image: Image.Image, max_side: int) -> str:
    rgb = image.convert("RGB")
    if max(rgb.size) > max_side:
        rgb.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
    return _encode_jpeg(rgb)


def _render_viewfinder(
    original: Image.Image,
    crop_box: tuple[int, int, int, int],
    max_side: int,
) -> str:
    """Render a single composite image highlighting ``crop_box`` on ``original``."""
    orig_w, orig_h = original.size
    rgb = original.convert("RGB")
    if max(rgb.size) > max_side:
        rgb.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
    rw, rh = rgb.size
    sx = rw / orig_w
    sy = rh / orig_h
    left = max(0, min(int(round(crop_box[0] * sx)), rw - 1))
    top = max(0, min(int(round(crop_box[1] * sy)), rh - 1))
    right = max(left + 1, min(int(round(crop_box[2] * sx)), rw))
    bottom = max(top + 1, min(int(round(crop_box[3] * sy)), rh))

    composite = ImageEnhance.Brightness(rgb).enhance(_OUTSIDE_BRIGHTNESS)
    composite.paste(rgb.crop((left, top, right, bottom)), (left, top))
    draw = ImageDraw.Draw(composite)
    draw.rectangle(
        (left, top, max(left, right - 1), max(top, bottom - 1)),
        outline=_FRAME_COLOR,
        width=_FRAME_WIDTH,
    )
    return _encode_jpeg(composite)


class OllamaValidator:
    """Compare original and candidate crop using a local Ollama vision model."""

    def __init__(
        self,
        base_url: str,
        model: str = DEFAULT_MODEL,
        *,
        timeout: float = DEFAULT_TIMEOUT,
        max_side: int = MAX_IMAGE_SIDE,
        concurrency: int = DEFAULT_CONCURRENCY,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = float(timeout)
        self.max_side = int(max_side)
        self.concurrency = max(1, int(concurrency))

    def validate_crop(
        self,
        original: Image.Image,
        crop: Image.Image,
        *,
        crop_box: tuple[int, int, int, int] | None = None,
    ) -> tuple[str, str]:
        """Return ``(verdict, reason)``; fail-safe to ``("unavailable", ...)``."""
        if crop_box is not None:
            prompt = _PROMPT_BOX
            images = [_render_viewfinder(original, crop_box, self.max_side)]
        else:
            prompt = _PROMPT_PAIR
            images = [
                _encode_image(original, self.max_side),
                _encode_image(crop, self.max_side),
            ]
        payload = {
            "model": self.model,
            "stream": False,
            "think": False,
            "format": "json",
            "options": {
                "temperature": 0,
                "num_predict": _NUM_PREDICT,
                "num_ctx": _NUM_CTX,
            },
            "messages": [
                {
                    "role": "user",
                    "content": prompt,
                    "images": images,
                }
            ],
        }
        request = urllib.request.Request(
            f"{self.base_url}/api/chat",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as resp:
                raw_body = resp.read().decode("utf-8")
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            return ("unavailable", _clean_reason(exc))

        try:
            outer = json.loads(raw_body)
            content = outer["message"]["content"]
            parsed = json.loads(content)
            if not isinstance(parsed, dict):
                return ("unavailable", "invalid response payload")
        except (json.JSONDecodeError, KeyError, TypeError) as exc:
            return ("unavailable", _clean_reason(exc))

        verdict = str(parsed.get("resultado", "")).strip().lower()
        if verdict not in _VALID_VERDICTS:
            return ("unavailable", f"unexpected verdict: {_clean_reason(verdict)}")
        return (verdict, _clean_reason(parsed.get("motivo", "")))
