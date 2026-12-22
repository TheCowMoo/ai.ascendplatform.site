"""Suggest alt text and a description for an uploaded image.

The Media tab requires both before an upload is saved. That rule is right (screen
readers and the AI both depend on it) but it is friction, so the console offers:

* ``from_filename`` - instant and free: ``christmas-cake.jpg`` -> "Christmas cake";
* ``suggest`` - an optional vision-model call the person asks for with a button.

``suggest`` sends a downscaled JPEG (never the original file) to the first configured
vision provider through its OpenAI-compatible endpoint, obeys the client's credit
guard, records usage against the client, and falls back to the filename when no
provider is configured or the call fails. Nothing is stored: the person reviews the
text and the normal upload saves it.
"""

import base64
import io
import json
import os
import re

import model_compat

MAX_INPUT_BYTES = 15 * 1024 * 1024
MAX_SIDE = 1024
ALT_LIMIT = 300
DESCRIPTION_LIMIT = 2000

# Vision-capable providers, in order, with their OpenAI-compatible endpoints.
VISION_PROVIDERS = (
    ("gemini", "https://generativelanguage.googleapis.com/v1beta/openai/"),
    ("anthropic", "https://api.anthropic.com/v1/"),
)

PROMPT = (
    "You write accessible image text for a small business website. Look at the image "
    "and reply with JSON only, no prose: "
    '{"alt": "<what is visible, under 120 characters, no \\"image of\\">", '
    '"description": "<one or two sentences: what it shows and where it would fit, '
    'e.g. a blog header or a product page>"}'
)


class DescribeError(ValueError):
    """The upload cannot be described (wrong type, too large, unreadable)."""


def from_filename(name):
    """A readable label from a file name, or ``""`` for camera names like IMG_1234."""
    stem = os.path.splitext(os.path.basename(str(name or "")))[0]
    stem = re.sub(r"[_\-.]+", " ", stem)
    stem = re.sub(r"\s+", " ", stem).strip()
    if not stem or re.fullmatch(r"(?i)(img|dsc|pxl|photo|image|screenshot|scan)?\s*[\d\s]*", stem):
        return ""
    stem = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", stem)       # camelCase -> camel Case
    words = stem.split(" ")
    text = " ".join([words[0].capitalize()] + [w.lower() for w in words[1:]])
    return text[:ALT_LIMIT]


def _jpeg_preview(data):
    """A small JPEG of the image: fewer tokens, and the original never leaves the server."""
    from PIL import Image

    try:
        image = Image.open(io.BytesIO(data))
        image.load()
    except Exception:
        raise DescribeError("That file is not an image we can read.")
    if image.mode not in ("RGB", "L"):
        image = image.convert("RGB")
    image.thumbnail((MAX_SIDE, MAX_SIDE))
    out = io.BytesIO()
    image.save(out, "JPEG", quality=80)
    return out.getvalue()


def _vision_clients():
    """``[(provider, client, model), ...]`` for configured vision providers."""
    import llm
    from openai import OpenAI

    chain = []
    for provider, default_base in VISION_PROVIDERS:
        spec = llm.PROVIDERS.get(provider) or {}
        if not spec.get("vision"):
            continue
        key = llm._env(spec.get("env_key", ""))
        if not key:
            continue
        base = (llm._env(spec["base_url_env"]) if spec.get("base_url_env") else "") \
            or default_base
        chain.append((provider, OpenAI(api_key=key, base_url=base, max_retries=0,
                                       timeout=30), llm._resolve_model(spec)))
    return chain


def _parse(text):
    """``(alt, description)`` from the model's reply, tolerating code fences."""
    raw = str(text or "").strip()
    match = re.search(r"\{.*\}", raw, re.S)
    if not match:
        return "", ""
    try:
        data = json.loads(match.group(0))
    except ValueError:
        return "", ""
    alt = " ".join(str(data.get("alt") or "").split())[:ALT_LIMIT]
    description = " ".join(str(data.get("description") or "").split())[:DESCRIPTION_LIMIT]
    return alt, description


def suggest(data, mime, filename, org_id=None, clients=None):
    """``{"alt", "description", "source"}`` for an image.

    ``source`` is ``"ai"`` when a model answered, ``"filename"`` otherwise. ``clients``
    exists for tests; production resolves the configured providers.
    """
    fallback = from_filename(filename)
    result = {"alt": fallback, "description": fallback, "source": "filename"}
    if not str(mime or "").startswith("image/"):
        raise DescribeError("Suggestions work for images. Add the text for this file yourself.")
    if not data or len(data) > MAX_INPUT_BYTES:
        raise DescribeError("That image is too large to describe.")
    preview = _jpeg_preview(data)

    import usage as usage_service

    # Same refusal as every other model call when a client is out of credits.
    usage_service.guard(org_id)
    chain = _vision_clients() if clients is None else clients
    url = "data:image/jpeg;base64," + base64.b64encode(preview).decode("ascii")
    for provider, client, model in chain:
        try:
            resp = client.chat.completions.create(**model_compat.prepare({
                "model": model, "max_tokens": 300, "temperature": 0.2,
                "messages": [{"role": "user", "content": [
                    {"type": "text", "text": PROMPT},
                    {"type": "image_url", "image_url": {"url": url}},
                ]}]}))
        except Exception:
            continue
        try:
            split = usage_service.normalise_openai(getattr(resp, "usage", None), model)
            usage_service.record_model(
                provider=provider, model_configured=model,
                model_returned=split.get("model") or model, label="media:describe",
                split=split, usage_source="raw" if split.get("seen") else "missing",
                org_id=org_id)
        except Exception:
            pass          # a broken meter must not lose the suggestion
        alt, description = _parse(resp.choices[0].message.content)
        if alt:
            return {"alt": alt, "description": description or alt, "source": "ai"}
    return result
