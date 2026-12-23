"""The price list, in dollars, and the arithmetic that turns tokens into credits.

Providers publish prices in dollars per million tokens, per minute and per image, and
they price cached input differently from fresh input. So the rate card stores **dollars
exactly as the dashboard shows them** - copy the number, do not convert it - and the
conversion lives here, in one place.

Units:
    1 credit       = $0.001
    1 milli-credit = $0.000001        (what the database stores)

That choice keeps cheap calls out of the rounding bin:

    milli = tokens x dollars_per_1M      (1M tokens x $R/M = $R = R million milli)

**Where a price comes from.** A row the operator saved always wins. Without one, the
provider's published price in ``BUILT_IN`` applies, so a model the app ships with is never
free by accident. Any other model stays unpriced: a guessed price is worse than a missing
one, so ``price_model`` returns None and the event says so. Changing a rate only affects
future events, because every event snapshots the credits it cost.
"""

import datetime
import json
import re

from db import get_connection

CREDITS_PER_USD = 1000
MILLI_PER_CREDIT = 1000
MILLI_PER_USD = CREDITS_PER_USD * MILLI_PER_CREDIT

KINDS = ("model", "voice", "image", "video")

FIELDS = ("input_per_1m", "cached_input_per_1m", "cache_write_per_1m",
          "output_per_1m", "per_unit", "note")


# Published prices, checked 2026-12-22. Sources: platform.claude.com pricing,
# api-docs.deepseek.com pricing, ai.google.dev pricing. Optional keys:
#   from   the UTC date a price starts; the latest one that has started applies
#   over   (prompt tokens, multiplier): a longer prompt costs more for the whole request
#   peak   multiplier during DeepSeek's peak hours
BUILT_IN = (
    {"provider": "deepseek", "models": ("deepseek-flash", "deepseek-v4-flash"),
     "input_per_1m": 0.15, "cached_input_per_1m": 0.003, "output_per_1m": 0.60, "peak": 2},
    {"provider": "deepseek", "models": ("deepseek-v4-pro",),
     "input_per_1m": 0.66, "cached_input_per_1m": 0.022, "output_per_1m": 1.98, "peak": 2},
    {"provider": "anthropic", "models": ("claude-haiku-5-5",),
     "input_per_1m": 0.10, "cached_input_per_1m": 0.01, "cache_write_per_1m": 0.125,
     "output_per_1m": 0.50, "over": (100000, 5)},
    {"provider": "anthropic", "models": ("claude-sonnet-5-6", "claude-sonnet-5-5"),
     "input_per_1m": 2.0, "cached_input_per_1m": 0.10, "cache_write_per_1m": 2.50,
     "output_per_1m": 10.0},
    {"provider": "anthropic", "models": ("claude-opus-5-6",),
     "input_per_1m": 4.0, "cached_input_per_1m": 0.20, "cache_write_per_1m": 5.0,
     "output_per_1m": 20.0},
    {"provider": "gemini", "models": ("gemini-3.8-flash",),
     "input_per_1m": 0.75, "cached_input_per_1m": 0.075, "output_per_1m": 3.75},
    {"provider": "gemini", "models": ("gemini-3.8-flash",), "from": "2027-01-01",
     "input_per_1m": 1.50, "cached_input_per_1m": 0.15, "output_per_1m": 7.50},
    # Listening ($0.005) plus speaking ($0.018) for each minute the session is open.
    {"provider": "gemini", "kind": "voice", "per_unit": 0.023,
     "models": ("gemini-3.8-live", "gemini-3.8-live-extended-thinking")},
    {"provider": "gemini", "kind": "image", "per_unit": 0.0336,
     "models": ("gemini-3.1-flash-lite-image", "gemini-nano-banana-2.1")},
    {"provider": "gemini", "kind": "image", "per_unit": 0.067,
     "models": ("gemini-3.1-flash-image",)},
    # 720p, the size generate_video asks for.
    {"provider": "gemini", "kind": "video", "per_unit": 0.07,
     "models": ("gemini-omni-1.2-flash",)},
)

PRICE_FIELDS = FIELDS[:-1]


def _utc_now():
    return datetime.datetime.now(datetime.timezone.utc)


def _deepseek_peak(when):
    """01:00-04:00 and 06:00-10:00 UTC, Monday to Friday. Chinese public holidays are
    off-peak at DeepSeek and are not known here, so those days read slightly high."""
    return when.weekday() < 5 and (1 <= when.hour < 4 or 6 <= when.hour < 10)


def _quiet_now():
    """Today at noon UTC, which is never a peak hour."""
    return _utc_now().replace(hour=12)


def built_in_rate(provider, model, kind="model", when=None, prompt_tokens=0):
    """The published price for a model the app knows, at this moment, or None."""
    when = when or _utc_now()
    today = when.strftime("%Y-%m-%d")
    names = _candidates(model)
    found = None
    for entry in BUILT_IN:
        if (entry["provider"] == provider and entry.get("kind", "model") == kind
                and entry.get("from", "") <= today
                and any(name in entry["models"] for name in names)):
            if found is None or entry.get("from", "") >= found.get("from", ""):
                found = entry
    if found is None:
        return None
    times, why = 1, []
    if found.get("peak") and _deepseek_peak(when):
        times *= found["peak"]
        why.append("peak hours")
    if found.get("over") and prompt_tokens > found["over"][0]:
        times *= found["over"][1]
        why.append("long prompt")
    rate = {field: round(float(found.get(field) or 0) * times, 6) for field in PRICE_FIELDS}
    rate.update({"provider": provider, "model": names[0] if names else model, "kind": kind,
                 "built_in": True,
                 "note": "published price" + (" (%s)" % ", ".join(why) if why else "")})
    return rate


def built_in_rates():
    """The published prices in force now, one row per model, for the rate card page."""
    # Off-peak, with the peak rule in words: a doubled price here would be copied into a
    # saved row, which does not change with the hour.
    quiet = _quiet_now()
    rows, seen = [], set()
    for entry in BUILT_IN:
        for model in entry["models"]:
            key = (entry["provider"], model, entry.get("kind", "model"))
            if key not in seen:
                seen.add(key)
                row = built_in_rate(*key, when=quiet)
                extra = []
                if entry.get("peak"):
                    extra.append("x%g in peak hours" % entry["peak"])
                if entry.get("over"):
                    extra.append("x%g over %dk tokens in one call"
                                 % (entry["over"][1], entry["over"][0] // 1000))
                if extra:
                    row["note"] = "published price, " + ", ".join(extra)
                rows.append(row)
    return rows


def warning(row):
    """A sentence when a saved price is nowhere near the published one, or ''.

    Every model on a live install was once saved at $0.001 per million tokens, so clients
    were charged about a thousandth of what their work cost and nothing said so.
    """
    known = built_in_rate(row.get("provider"), row.get("model"), row.get("kind") or "model",
                          when=_quiet_now())
    if not known:
        return ""
    for field in ("input_per_1m", "output_per_1m", "per_unit"):
        ours, theirs = float(row.get(field) or 0), known[field]
        if theirs and ours < theirs / 4:
            return ("Too low: the published price is $%g, so clients are charged less than "
                    "this costs. Delete this row to use the published price." % theirs)
    return ""


def _as_dict(row):
    return {key: row[key] for key in row.keys()}


def credits(milli):
    """The display number: milli-credits as credits, three decimals."""
    if milli is None:
        return None
    return round(float(milli) / MILLI_PER_CREDIT, 3)


def set_rate(provider, model, kind="model", **values):
    """Create or replace one price row. ``values`` are FIELDS, in dollars."""
    provider = (provider or "").strip().lower()
    model = (model or "").strip()
    kind = (kind or "model").strip().lower()
    if not provider or not model:
        raise ValueError("a rate needs a provider and a model")
    if kind not in KINDS:
        raise ValueError("kind must be one of: %s" % ", ".join(KINDS))
    payload = {field: values.get(field, 0) for field in FIELDS[:-1]}
    payload["note"] = str(values.get("note") or "")
    with get_connection() as conn:
        existing = conn.execute(
            "SELECT id FROM rate_card WHERE provider = ? AND model = ? AND kind = ?",
            (provider, model, kind),
        ).fetchone()
        if existing:
            assignments = ", ".join("%s = ?" % field for field in FIELDS)
            conn.execute(
                "UPDATE rate_card SET %s WHERE id = ?" % assignments,
                tuple(payload[field] for field in FIELDS) + (existing["id"],),
            )
            row = conn.execute(
                "SELECT * FROM rate_card WHERE id = ?", (existing["id"],)).fetchone()
            return _as_dict(row)
        conn.execute(
            "INSERT INTO rate_card (provider, model, kind, %s) VALUES (?, ?, ?, %s)"
            % (", ".join(FIELDS), ", ".join("?" for _ in FIELDS)),
            tuple([provider, model, kind] + [payload[field] for field in FIELDS]),
        )
        row = conn.execute(
            "SELECT * FROM rate_card WHERE provider = ? AND model = ? AND kind = ?",
            (provider, model, kind),
        ).fetchone()
    return _as_dict(row)


def _candidates(model):
    """Model strings a rate may have been filed under, most specific first.

    A provider can return a dated name (``claude-sonnet-4-5-20250929``) for the alias
    that was configured, and the LiteLLM gateway rewrites ids to ``provider/model``.
    Both are the same price, so both are tried before reporting a missing rate.
    """
    base = (model or "").strip()
    values = []
    for value in (base, base.split("/", 1)[-1] if "/" in base else ""):
        value = value.strip()
        if value and value not in values:
            values.append(value)
        dated = re.sub(r"-\d{8}$", "", value) if value else ""
        if dated and dated not in values:
            values.append(dated)
    return values


def rate_for(provider, model, kind="model", prompt_tokens=0):
    """The saved price for this provider/model, else the published one, else None."""
    provider = (provider or "").strip().lower()
    kind = (kind or "model").strip().lower()
    names = _candidates(model)
    if not provider or not names:
        return None
    marks = ", ".join("?" for _ in names)
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM rate_card WHERE provider = ? AND kind = ? AND model IN (%s)"
            % marks,
            tuple([provider, kind] + names),
        ).fetchall()
    by_model = {row["model"]: _as_dict(row) for row in rows}
    for name in names:
        if name in by_model:
            return by_model[name]
    return built_in_rate(provider, model, kind, prompt_tokens=prompt_tokens)


def _effective(rate, field):
    """A zero discount is not a discount.

    A provider that does not price cached input separately should not make it free, and
    a card filled in with only ``input_per_1m`` must not charge nothing for output. Any
    missing specific rate falls back to the base input rate - the conservative reading
    of "I did not fill this in".
    """
    value = float(rate.get(field) or 0)
    if value:
        return value
    return float(rate.get("input_per_1m") or 0)


def price_model(provider, model, split):
    """``(milli_credits, rate)`` for one model call, or ``(None, None)``.

    ``split`` carries ``input_uncached``, ``input_cached``, ``cache_write`` and
    ``output``. ``milli = tokens x dollars`` because both sides are per million.
    """
    prompt = sum(int(split.get(bucket) or 0)
                 for bucket in ("input_uncached", "input_cached", "cache_write"))
    rate = rate_for(provider, model, "model", prompt_tokens=prompt)
    if not rate:
        return None, None
    milli = (
        float(split.get("input_uncached") or 0) * float(rate.get("input_per_1m") or 0)
        + float(split.get("input_cached") or 0) * _effective(rate, "cached_input_per_1m")
        + float(split.get("cache_write") or 0) * _effective(rate, "cache_write_per_1m")
        + float(split.get("output") or 0) * _effective(rate, "output_per_1m")
    )
    return int(round(milli)), rate


def price_unit(provider, model, kind, quantity):
    """``(milli_credits, rate)`` for voice seconds, images or video seconds.

    Voice is priced per minute, images per image and video per second.
    """
    rate = rate_for(provider, model, kind)
    if not rate:
        return None, None
    per_unit = float(rate.get("per_unit") or 0)
    if not per_unit:
        return None, None
    quantity = float(quantity or 0)
    if kind == "voice":
        # per_unit is dollars per minute; the caller counts seconds.
        dollars = quantity / 60.0 * per_unit
    else:
        dollars = quantity * per_unit
    return int(round(dollars * MILLI_PER_USD)), rate


def list_rates():
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM rate_card ORDER BY provider, model, kind").fetchall()
    return [dict(item, warning=warning(item)) for item in map(_as_dict, rows)]


def delete_rate(rate_id):
    with get_connection() as conn:
        conn.execute("DELETE FROM rate_card WHERE id = ?", (rate_id,))
    return True


def missing_rates():
    """What has been used and still has no price - the operator's to-do list.

    Voice, images and video count too. A model priced since its last unpriced call is
    done, so it is not listed.
    """
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT kind, provider, model_returned, model_configured, COUNT(*) AS calls "
            "FROM usage_events WHERE credits_milli IS NULL "
            "GROUP BY kind, provider, model_returned, model_configured ORDER BY calls DESC"
        ).fetchall()

    def priced(row):
        rate = rate_for(row["provider"], row["model_returned"] or row["model_configured"],
                        row["kind"])
        return bool(rate and (row["kind"] == "model" or rate.get("per_unit")))

    return [row for row in map(_as_dict, rows) if not priced(row)]


def load_json(path):
    """Import a rate card from a JSON list of rows. Returns how many were written.

    Shape: [{"provider": "deepseek", "model": "deepseek-chat",
             "input_per_1m": 0.27, "cached_input_per_1m": 0.07,
             "output_per_1m": 1.10, "note": "list price 2026-10"}]
    """
    with open(path, encoding="utf-8") as handle:
        rows = json.load(handle)
    if not isinstance(rows, list):
        raise ValueError("expected a JSON list of rate rows")
    written = 0
    for row in rows:
        set_rate(row.get("provider"), row.get("model"), row.get("kind") or "model",
                 **{field: row.get(field, 0) for field in FIELDS})
        written += 1
    return written


def _main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print("usage: python -m rates show | import <file.json>")
        return 0
    if argv[0] == "show":
        for row in list_rates():
            print("#%(id)s %(provider)s/%(model)s [%(kind)s] in %(input_per_1m)s "
                  "cached %(cached_input_per_1m)s write %(cache_write_per_1m)s "
                  "out %(output_per_1m)s unit %(per_unit)s  %(note)s" % row)
        return 0
    if argv[0] == "import" and len(argv) > 1:
        print("imported %d rate(s)" % load_json(argv[1]))
        return 0
    print("unknown command")
    return 2


if __name__ == "__main__":
    import sys

    raise SystemExit(_main(sys.argv[1:]))
