"""Short poem generation using Claude API."""

import base64
import io
import logging

import anthropic
from PIL import Image

logger = logging.getLogger(__name__)


_MAX_API_BYTES = 5 * 1024 * 1024  # Claude API image limit
_MAX_DIMENSION = 1568             # longest edge Claude recommends for vision


def _to_jpeg_bytes(image_bytes: bytes) -> bytes:
    """Convert image to a JPEG small enough for the Claude API (<5 MB).

    Resizes to at most 1568px on the longest edge, then lowers quality
    if the result is still over the limit.
    """
    img = Image.open(io.BytesIO(image_bytes))
    if img.mode not in ("RGB", "L"):
        img = img.convert("RGB")

    # Resize if either dimension exceeds the max
    if max(img.width, img.height) > _MAX_DIMENSION:
        img.thumbnail((_MAX_DIMENSION, _MAX_DIMENSION), Image.LANCZOS)

    for quality in (85, 70, 55):
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=quality)
        if buf.tell() <= _MAX_API_BYTES:
            return buf.getvalue()

    raise ValueError(f"Could not compress image below {_MAX_API_BYTES} bytes")


def generate_poem(image_bytes: bytes, location: str, api_key: str = "") -> str:
    """Generate a short poem inspired by the photo and its location.

    api_key is optional; falls back to the ANTHROPIC_API_KEY environment variable.
    Returns the poem text, or an empty string on failure (non-fatal).
    """
    client = anthropic.Anthropic(api_key=api_key if api_key else None)

    try:
        jpeg_bytes = _to_jpeg_bytes(image_bytes)
    except Exception as exc:
        logger.warning("Image conversion failed, skipping poem: %s", exc)
        return ""

    image_data = base64.standard_b64encode(jpeg_bytes).decode("utf-8")

    try:
        response = client.messages.create(
            model="claude-opus-4-6",
            max_tokens=300,
            messages=[{
                "role": "user",
                "content": [
                    {
                        "type": "image",
                        "source": {
                            "type": "base64",
                            "media_type": "image/jpeg",
                            "data": image_data,
                        },
                    },
                    {
                        "type": "text",
                        "text": (
                            f"Write a short, evocative poem (4–8 lines) inspired by "
                            f"this photo taken in {location}. "
                            "Let the image and the place speak together. No title needed."
                        ),
                    },
                ],
            }],
        )
        poem = next(
            (block.text for block in response.content if block.type == "text"), ""
        )
        logger.info("Poem generated (%d chars)", len(poem))
        return poem
    except Exception as exc:
        logger.warning("Poem generation failed (email will still send): %s", exc)
        return ""
