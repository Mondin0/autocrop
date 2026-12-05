"""Synchronous local visual validators (Ollama V3-02 & llama-server pool V3-03)."""

from __future__ import annotations

import base64
import io
import json
import queue
import urllib.error
import urllib.request
from collections.abc import Sequence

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


def _resized_rgb(image: Image.Image, max_side: int) -> Image.Image:
    """Return an RGB image scaled to at most ``max_side`` without mutating ``image``."""
    rgb = image if image.mode == "RGB" else image.convert("RGB")
    w, h = rgb.size
    longest = max(w, h)
    if longest > max_side:
        scale = max_side / longest
        new_size = (max(1, int(round(w * scale))), max(1, int(round(h * scale))))
        return rgb.resize(new_size, Image.Resampling.LANCZOS, reducing_gap=2.0)
    return rgb


def _encode_image(image: Image.Image, max_side: int) -> str:
    return _encode_jpeg(_resized_rgb(image, max_side))


def _render_viewfinder(
    original: Image.Image,
    crop_box: tuple[int, int, int, int],
    max_side: int,
) -> str:
    """Render a single composite image highlighting ``crop_box`` on ``original``."""
    orig_w, orig_h = original.size
    rgb = _resized_rgb(original, max_side)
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


def _parse_verdict_json(content: str) -> tuple[str, str]:
    try:
        parsed = json.loads(content)
        if not isinstance(parsed, dict):
            return ("unavailable", "invalid response payload")
    except (json.JSONDecodeError, TypeError) as exc:
        return ("unavailable", _clean_reason(exc))

    verdict = str(parsed.get("resultado", "")).strip().lower()
    if verdict not in _VALID_VERDICTS:
        return ("unavailable", f"unexpected verdict: {_clean_reason(verdict)}")
    return (verdict, _clean_reason(parsed.get("motivo", "")))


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
        except (json.JSONDecodeError, KeyError, TypeError) as exc:
            return ("unavailable", _clean_reason(exc))

        return _parse_verdict_json(content)


class LlamaServerValidator:
    """Pool of local llama-server OpenAI-compatible vision replicas (V3-03).

    Uses a 1-to-1 slot queue across ``base_urls`` so each ``--parallel 1``
    replica handles at most one request at a time, and places the static
    instruction prompt in ``role: system`` to reuse KV/recurrent prefix cache.
    """

    def __init__(
        self,
        base_urls: Sequence[str],
        *,
        timeout: float = DEFAULT_TIMEOUT,
        max_side: int = MAX_IMAGE_SIDE,
    ) -> None:
        cleaned = tuple(
            url.strip().rstrip("/") for url in base_urls if isinstance(url, str) and url.strip()
        )
        if not cleaned:
            raise ValueError("at least one llama-server base URL is required")
        self.base_urls = cleaned
        self.timeout = float(timeout)
        self.max_side = int(max_side)
        self.concurrency = len(cleaned)
        self._slots: queue.Queue[str] = queue.Queue()
        for url in cleaned:
            self._slots.put(url)

    def validate_crop(
        self,
        original: Image.Image,
        crop: Image.Image,
        *,
        crop_box: tuple[int, int, int, int] | None = None,
    ) -> tuple[str, str]:
        """Return ``(verdict, reason)``; fail-safe to ``("unavailable", ...)``."""
        if crop_box is not None:
            system_prompt = _PROMPT_BOX
            encoded = [_render_viewfinder(original, crop_box, self.max_side)]
        else:
            system_prompt = _PROMPT_PAIR
            encoded = [
                _encode_image(original, self.max_side),
                _encode_image(crop, self.max_side),
            ]
        user_content = [
            {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{img}"}}
            for img in encoded
        ]
        body = json.dumps({
            "temperature": 0,
            "max_tokens": _NUM_PREDICT,
            "response_format": {"type": "json_object"},
            "chat_template_kwargs": {"enable_thinking": False},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_content},
            ],
        }).encode("utf-8")

        base_url = self._slots.get()
        try:
            request = urllib.request.Request(
                f"{base_url}/v1/chat/completions",
                data=body,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            try:
                with urllib.request.urlopen(request, timeout=self.timeout) as resp:
                    raw_body = resp.read().decode("utf-8")
            except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
                return ("unavailable", _clean_reason(exc))
        finally:
            self._slots.put(base_url)

        try:
            outer = json.loads(raw_body)
            content = outer["choices"][0]["message"]["content"]
        except (json.JSONDecodeError, KeyError, IndexError, TypeError) as exc:
            return ("unavailable", _clean_reason(exc))

        return _parse_verdict_json(content)
