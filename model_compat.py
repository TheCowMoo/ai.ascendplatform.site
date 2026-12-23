"""Current model names, and the request rules that differ between model generations.

Providers retire model ids and change what a request may contain. Both used to be spread
over every caller; this module is the one place that knows, and it has no dependencies so
``llm``, ``app`` and the media tools can all use it.

* **Retired names.** ``current`` turns an id the provider has switched off into the one
  that replaced it, so a name saved in Settings or .env long ago keeps working. Only ids
  that no longer answer are listed - a model that still works is never swapped.
* **Request rules.** ``prepare`` adjusts one chat request:
  Claude 5 refuses ``temperature``/``top_p``/``top_k`` and forced tool choice; DeepSeek
  thinks by default and then refuses a tool conversation that does not replay its
  reasoning, which AutoGen drops, so thinking is turned off; Gemini 3 always thinks.
  Thinking counts toward ``max_tokens``, so a small limit would return an empty answer.
* **Gemini 3 thought signatures.** ``SignatureStore`` keeps the signature Google attaches
  to a tool call and puts it back when AutoGen replays that call without it.
"""

import re

DEEPSEEK_MODEL = "deepseek-flash"
CLAUDE_MODEL = "claude-sonnet-5-6"
GEMINI_MODEL = "gemini-3.8-flash"
GEMINI_IMAGE_MODEL = "gemini-3.1-flash-lite-image"
GEMINI_VIDEO_MODEL = "gemini-omni-1.2-flash"

# (pattern, replacement). Matched against the id without a "provider/" prefix.
RETIRED = (
    (r"deepseek-(chat|reasoner)", DEEPSEEK_MODEL),
    (r"claude-sonnet-4-5(-\d{8})?", CLAUDE_MODEL),
    (r"claude-sonnet-4(-0|-\d{8})?", CLAUDE_MODEL),
    (r"claude-3-[57]-sonnet-.+", CLAUDE_MODEL),
    (r"veo-[\d.]+-.+", GEMINI_VIDEO_MODEL),
    # Google says 1.1 is forwarded to 1.2, but the live call answered "not found".
    (r"gemini-omni-(1\.1-flash|flash-preview)", GEMINI_VIDEO_MODEL),
    # Imagen never answered generate_content, the call generate_image makes.
    (r"imagen-.+", GEMINI_IMAGE_MODEL),
)

# Room for thinking, on top of (or instead of) what the caller asked for. 20,000 stays
# under the size at which the Anthropic SDK insists on streaming.
AGENT_MAX_TOKENS = 20000
THINKING_ROOM = 2000

# Google's documented placeholder for a tool call whose signature is not available.
NO_SIGNATURE = "skip_thought_signature_validator"


def current(model):
    """The id to call: ``model`` itself, or its replacement when it was retired."""
    name = str(model or "").strip()
    prefix, slash, bare = name.rpartition("/")
    for pattern, replacement in RETIRED:
        if re.fullmatch(pattern, bare):
            return prefix + slash + replacement
    return name


def _bare(model):
    return str(model or "").rsplit("/", 1)[-1]


def is_claude_5(model):
    return bool(re.match(r"claude-[a-z]+-([5-9]|\d{2,})(-|$)", _bare(model)))


def is_gemini_3(model):
    return bool(re.match(r"gemini-([3-9]|\d{2,})([.-]|$)", _bare(model)))


def is_thinking_deepseek(model):
    return bool(re.match(r"deepseek-(flash|pro|v[4-9])", _bare(model)))


def prepare(kwargs, agent=False):
    """A copy of one chat request that its model will accept.

    ``agent`` marks the long tool-using runs, which need much more room than a chat reply.
    """
    request = dict(kwargs)
    model = request.get("model")
    if is_claude_5(model):
        for name in ("temperature", "top_p", "top_k"):
            request.pop(name, None)
        choice = request.get("tool_choice")
        if isinstance(choice, dict) and choice.get("type") in ("any", "tool"):
            request["tool_choice"] = {"type": "auto"}
    if is_thinking_deepseek(model):
        body = dict(request.get("extra_body") or {})
        body.setdefault("thinking", {"type": "disabled"})
        request["extra_body"] = body
    if is_claude_5(model) or is_gemini_3(model):
        limit = request.get("max_tokens")
        if isinstance(limit, int):
            request["max_tokens"] = (max(limit, AGENT_MAX_TOKENS) if agent
                                     else limit + THINKING_ROOM)
    return request


def _signature(call):
    """The thought signature on a tool call from the OpenAI SDK, or ''."""
    extra = (getattr(call, "model_extra", None) or {}).get("extra_content") or {}
    google = extra.get("google") if isinstance(extra, dict) else None
    return str((google or {}).get("thought_signature") or "")


class SignatureStore:
    """Thought signatures by tool-call id, for one client's conversation."""

    def __init__(self):
        self._by_id = {}
        self._stream_ids = {}

    def remember(self, response):
        for choice in getattr(response, "choices", None) or []:
            for call in getattr(getattr(choice, "message", None), "tool_calls", None) or []:
                self._keep(getattr(call, "id", None), _signature(call))

    def remember_chunk(self, chunk):
        """A stream names the call id once and may send the signature later."""
        for choice in getattr(chunk, "choices", None) or []:
            for call in getattr(getattr(choice, "delta", None), "tool_calls", None) or []:
                index = getattr(call, "index", 0)
                if getattr(call, "id", None):
                    self._stream_ids[index] = call.id
                self._keep(self._stream_ids.get(index), _signature(call))

    def _keep(self, call_id, signature):
        if call_id and signature:
            self._by_id[call_id] = signature

    def restore(self, messages):
        """The same messages, with every assistant tool call carrying its signature."""
        restored = []
        for message in messages or []:
            calls = message.get("tool_calls") if isinstance(message, dict) else None
            if not calls:
                restored.append(message)
                continue
            calls = [dict(call) for call in calls]
            for position, call in enumerate(calls):
                if call.get("extra_content"):
                    continue
                signature = self._by_id.get(call.get("id"))
                # Parallel calls carry one signature, on the first call only.
                if not signature and position == 0:
                    signature = NO_SIGNATURE
                if signature:
                    call["extra_content"] = {"google": {"thought_signature": signature}}
            restored.append(dict(message, tool_calls=calls))
        return restored
