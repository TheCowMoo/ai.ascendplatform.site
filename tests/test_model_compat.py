"""Current model names and the request rules of each provider's newest models.

Run: python tests/test_model_compat.py

A local server stands in for the three providers and answers 400 to exactly what they
refuse, so the real AutoGen clients are exercised end to end. No outside network.
"""

import asyncio
import json
import os
import struct
import sys
import threading
import types
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import llm  # noqa: E402
import model_compat as mc  # noqa: E402
import tools.media as media  # noqa: E402

FAILED = []
SEEN = []


def check(name, got, want):
    ok = got == want
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else " - got %r want %r" % (got, want)))
    if not ok:
        FAILED.append(name)


def refusal(path, body):
    """What the real provider would complain about, or ''."""
    model = body.get("model", "")
    if model in ("deepseek-chat", "claude-sonnet-4-5"):
        return "model retired"
    if model.startswith("claude"):
        if {"temperature", "top_p", "top_k"} & set(body):
            return "sampling parameters are not supported"
        if (body.get("tool_choice") or {}).get("type") in ("any", "tool"):
            return "forced tool choice"
    if model.startswith("deepseek") and body.get("thinking") != {"type": "disabled"}:
        if any(m.get("role") == "assistant" for m in body["messages"]):
            return "reasoning_content must be passed back"
    if model.startswith("gemini"):
        for message in body["messages"]:
            calls = message.get("tool_calls")
            if calls and not ((calls[0].get("extra_content") or {}).get("google") or {}).get(
                    "thought_signature"):
                return "missing thought_signature"
    return ""


class Provider(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        SEEN.append(body)
        problem = refusal(self.path, body)
        if problem:
            return self.reply(400, {"error": {"type": "invalid_request_error",
                                              "message": problem}})
        claude = self.path.endswith("/messages")
        done = any(m.get("role") == "tool" or (isinstance(m.get("content"), list) and any(
            b.get("type") == "tool_result" for b in m["content"])) for m in body["messages"])
        if claude:
            content = [{"type": "thinking", "thinking": "", "signature": "s"}]
            content.append({"type": "text", "text": "Done."} if done else
                           {"type": "tool_use", "id": "toolu_1", "name": "lookup",
                            "input": {"q": "x"}})
            return self.reply(200, {
                "id": "m", "type": "message", "role": "assistant", "model": body["model"],
                "content": content, "stop_reason": "end_turn" if done else "tool_use",
                "stop_sequence": None, "usage": {"input_tokens": 5, "output_tokens": 5}})
        message = {"role": "assistant", "content": "Done."} if done else {
            "role": "assistant", "content": None, "tool_calls": [{
                "id": "call_1", "type": "function",
                "function": {"name": "lookup", "arguments": "{\"q\": \"x\"}"},
                "extra_content": {"google": {"thought_signature": "SIG-1"}}}]}
        self.reply(200, {
            "id": "c", "object": "chat.completion", "created": 1, "model": body["model"],
            "choices": [{"index": 0, "message": message,
                         "finish_reason": "stop" if done else "tool_calls"}],
            "usage": {"prompt_tokens": 5, "completion_tokens": 5, "total_tokens": 10}})

    def reply(self, status, payload):
        data = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def test_names():
    check("the retired DeepSeek name is replaced", mc.current("deepseek-chat"), mc.DEEPSEEK_MODEL)
    check("the retired Claude name is replaced", mc.current("claude-sonnet-4-5-20250929"),
          mc.CLAUDE_MODEL)
    check("a gateway prefix is kept", mc.current("anthropic/claude-sonnet-4-5"),
          "anthropic/" + mc.CLAUDE_MODEL)
    check("Veo is replaced", mc.current("veo-3.0-fast-generate-001"), mc.GEMINI_VIDEO_MODEL)
    for name in ("gemini-2.5-flash", "claude-sonnet-4-6", "deepseek-v4-pro", "my-model", ""):
        check("%r is left alone" % name, mc.current(name), name)
    check("every default is current", [mc.current(s["default_model"]) == s["default_model"]
                                       for s in llm.PROVIDERS.values()], [True] * 3)


def test_prepare():
    old = {"model": "claude-sonnet-4-6", "temperature": 0.2, "max_tokens": 800}
    check("an older model's request is untouched", mc.prepare(old), old)
    new = mc.prepare({"model": "claude-sonnet-5-6", "temperature": 0.2, "max_tokens": 800})
    check("Claude 5 gets no temperature and room to think", new,
          {"model": "claude-sonnet-5-6", "max_tokens": 800 + mc.THINKING_ROOM})
    check("Gemini 3 keeps its temperature", mc.prepare(
        {"model": "gemini-3.8-flash", "temperature": 0.2, "max_tokens": 300}),
        {"model": "gemini-3.8-flash", "temperature": 0.2, "max_tokens": 300 + mc.THINKING_ROOM})


async def _tool_run(provider, temperature):
    from autogen_agentchat.agents import AssistantAgent

    async def lookup(q: str) -> str:
        """Look something up."""
        return "found " + q

    client = llm.get_model_client(provider, temperature=temperature)
    agent = AssistantAgent("a", model_client=client, tools=[lookup], reflect_on_tool_use=True)
    result = await agent.run(task="Look up x")
    await client.close()
    return result.messages[-1].content


def test_agents_run():
    import usage

    server = ThreadingHTTPServer(("127.0.0.1", 0), Provider)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = "http://127.0.0.1:%d" % server.server_port
    values = {"DEEPSEEK_API_KEY": "k", "ANTHROPIC_API_KEY": "k", "GEMINI_API_KEY": "k",
              "DEEPSEEK_BASE_URL": base, "GEMINI_BASE_URL": base,
              # The names an existing install has saved.
              "MODEL": "deepseek-chat", "ANTHROPIC_MODEL": "claude-sonnet-4-5",
              "GEMINI_MODEL": "gemini-3.8-flash"}
    saved = (llm._env, usage.guard, usage.record_model, os.environ.get("ANTHROPIC_BASE_URL"))
    llm._env = lambda name, default="": values.get(name, default)
    usage.guard = lambda *a, **k: None
    usage.record_model = lambda **k: None
    os.environ["ANTHROPIC_BASE_URL"] = base
    try:
        for provider in ("deepseek", "anthropic", "gemini"):
            SEEN.clear()
            try:
                answer = asyncio.run(_tool_run(provider, 0.3))
            except Exception as exc:
                answer = "%s: %s" % (type(exc).__name__, exc)
            check("%s completes a run that uses a tool" % provider, answer, "Done.")
            if provider == "anthropic":
                blocks = [b for m in SEEN[-1]["messages"] if isinstance(m["content"], list)
                          for b in m["content"]]
                check("Claude sees its tool call and the result",
                      [(b["type"], b.get("content")) for b in blocks],
                      [("tool_use", None), ("tool_result", "found x")])
            if provider == "gemini":
                calls = [c for m in SEEN[-1]["messages"] for c in m.get("tool_calls") or []]
                check("Gemini gets its own signature back",
                      [c["extra_content"]["google"]["thought_signature"] for c in calls],
                      ["SIG-1"])
    finally:
        llm._env, usage.guard, usage.record_model = saved[:3]
        if saved[3] is None:
            os.environ.pop("ANTHROPIC_BASE_URL")
        else:
            os.environ["ANTHROPIC_BASE_URL"] = saved[3]
        server.shutdown()


def test_unknown_signature():
    calls = mc.SignatureStore().restore(
        [{"role": "assistant", "tool_calls": [{"id": "a"}, {"id": "b"}]}])[0]["tool_calls"]
    check("only the first call of an unsigned turn gets the placeholder",
          ["extra_content" in call for call in calls], [True, False])


def test_image_client_stays_open():
    """The real SDK client, so its close-on-garbage-collection behaviour is in play."""
    from google import genai

    sent = []

    class Gemini(Provider):
        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            sent.append(self.path)
            self.reply(200, {"candidates": [{"content": {"parts": [
                {"inlineData": {"mimeType": "image/png", "data": "UE5H"}}]}}]})

    server = ThreadingHTTPServer(("127.0.0.1", 0), Gemini)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    saved = (media._client, media.model)
    media._client = lambda: genai.Client(api_key="k", http_options={
        "base_url": "http://127.0.0.1:%d" % server.server_port})
    media.model = lambda: mc.GEMINI_IMAGE_MODEL
    try:
        try:
            data = media._generate_image_bytes("A house", "1:1")
        except Exception as exc:
            data = "%s: %s" % (type(exc).__name__, exc)
    finally:
        media._client, media.model = saved
        server.shutdown()
    check("an image comes back from the SDK", data, b"PNG")
    check("Imagen is replaced", mc.current("imagen-3.0-generate-002"), mc.GEMINI_IMAGE_MODEL)


def test_settings_test_button():
    """The page sends the group id, which is not always the name of its test."""
    import settings

    saved = settings._test_ghl
    settings._test_ghl = lambda org_id=None: {"ok": True, "output": "reached"}
    try:
        check("the platform email Test button runs its test",
              settings.test("platform_email")["output"], "reached")
    finally:
        settings._test_ghl = saved


def test_video():
    header = b"\0\0\0\x6cmvhd" + struct.pack(">IIIII", 0, 0, 0, 1000, 9600)
    check("the clip length is read from the file", media.video_seconds(header), 10)
    check("a file that does not say falls back", media.video_seconds(b"xx"), media.VIDEO_SECONDS)

    sent, states = {}, ["PROCESSING", "ACTIVE"]

    def create(**kwargs):
        sent.update(kwargs)
        return types.SimpleNamespace(output_video=types.SimpleNamespace(
            data=None, uri="https://example.test/v1beta/files/abc123:download?alt=media"))

    fake = types.SimpleNamespace(
        interactions=types.SimpleNamespace(create=create),
        files=types.SimpleNamespace(
            get=lambda name: types.SimpleNamespace(state=states.pop(0)),
            download=lambda file: b"MP4 " + file.encode()))
    saved = (media._client, media.time.sleep)
    media._client, media.time.sleep = (lambda: fake), (lambda seconds: None)
    try:
        data = media._generate_video_bytes("Bread rising", "9:16", 4)
    finally:
        media._client, media.time.sleep = saved
    check("the finished file is downloaded", data, b"MP4 files/abc123")
    check("the current video model is asked", sent["model"], mc.GEMINI_VIDEO_MODEL)
    check("Google keeps it long enough to deliver a file", sent["store"], True)
    check("the replaced video model is swapped", mc.current("gemini-omni-1.1-flash"),
          mc.GEMINI_VIDEO_MODEL)
    check("at the requested length", "about 4 seconds" in sent["input"], True)
    check("in the requested shape", sent["response_format"]["aspect_ratio"], "9:16")


def test_from_address():
    import settings

    field = settings.FIELDS["GHL_CLIENT_FROM_EMAIL"]
    check("a full address is kept", settings._validate(field, "hello@example.com"),
          "hello@example.com")
    check("blank is allowed", settings._validate(field, ""), "")
    try:
        settings._validate(field, "example.com")
        check("a bare domain is refused", False, True)
    except settings.SettingsError as exc:
        check("a bare domain is refused", "full email address" in str(exc), True)


if __name__ == "__main__":
    for test in (test_names, test_prepare, test_agents_run, test_unknown_signature,
                 test_image_client_stays_open, test_settings_test_button, test_video,
                 test_from_address):
        test()
    if FAILED:
        print("\nFAILED: %d" % len(FAILED))
        raise SystemExit(1)
    print("\nMODEL COMPAT OK")
