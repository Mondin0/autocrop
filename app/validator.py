"""Synchronous local visual validator backed by Ollama (stage V3-02)."""

from __future__ import annotations

import base64
import io
import json
import urllib.error
import urllib.request

from PIL import Image

DEFAULT_MODEL = "lfm3-vl"
DEFAULT_TIMEOUT = 60.0
MAX_IMAGE_SIDE = 512
_MAX_REASON_CHARS = 200
_NUM_PREDICT = 120
_VALID_VERDICTS = frozenset({"aceptable", "revision", "incierto"})

_PROMPT = (
    "La primera imagen es la foto original y la segunda es el recorte. "
    "Compara ambas. ¿El recorte conserva la acción y las personas importantes "
    "sin cortes problemáticos ni pérdida de una pelota relevante? "
    "No supongas que siempre hay pelota. Si no puedes estar seguro indica "
    "incierto. Responde solo JSON con los campos \"resultado\" "
    "(aceptable, revision o incierto) y \"motivo\" (una frase breve en "
    "español indicando qué elemento se cortó, faltó o quedó bien encuadrado "
    "y en qué parte de la foto)."
)


def _clean_reason(value: object) -> str:
    if value is None:
        return ""
    text = " ".join(str(value).split())
    return text[:_MAX_REASON_CHARS]


def _encode_image(image: Image.Image, max_side: int) -> str:
    rgb = image.convert("RGB")
    if max(rgb.size) > max_side:
        rgb.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    rgb.save(buf, format="JPEG", quality=85)
    return base64.b64encode(buf.getvalue()).decode("ascii")


class OllamaValidator:
    """Compare original and candidate crop using a local Ollama vision model."""

    def __init__(
        self,
        base_url: str,
        model: str = DEFAULT_MODEL,
        *,
        timeout: float = DEFAULT_TIMEOUT,
        max_side: int = MAX_IMAGE_SIDE,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = float(timeout)
        self.max_side = int(max_side)

    def validate_crop(
        self, original: Image.Image, crop: Image.Image
    ) -> tuple[str, str]:
        """Return ``(verdict, reason)``; fail-safe to ``("unavailable", ...)``."""
        payload = {
            "model": self.model,
            "stream": False,
            "think": False,
            "format": "json",
            "options": {"temperature": 0, "num_predict": _NUM_PREDICT},
            "messages": [
                {
                    "role": "user",
                    "content": _PROMPT,
                    "images": [
                        _encode_image(original, self.max_side),
                        _encode_image(crop, self.max_side),
                    ],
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
