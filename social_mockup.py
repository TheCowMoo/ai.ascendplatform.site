"""Platform mockups for social posts: how a post will look on the network it goes to.

A client approves a post by looking at it, so the preview has to look like the feed it
lands in (a Facebook post, an Instagram square, a LinkedIn update, a post on X...) and
not like a document about a post. This module is the one renderer: Studio's canvas shows
``document()`` in its sandboxed frame, and the Social posts page shows ``card()`` with
``CSS`` from ``/api/social``.

Everything is static HTML and CSS (no script): the Studio frame is ``sandbox=""`` and the
console runs under ``script-src 'self'``. Every value from a post is escaped here.
"""

import datetime
import html
import re

LABELS = {
    "facebook": "Facebook", "instagram": "Instagram", "linkedin": "LinkedIn",
    "google": "Google Business", "tiktok": "TikTok", "twitter": "X",
    "youtube": "YouTube", "pinterest": "Pinterest", "threads": "Threads",
    "bluesky": "Bluesky", "community": "Community",
}
STATUS = {"draft": "Draft - waiting for approval", "approved": "Approved",
          "scheduled": "Scheduled", "published": "Posted", "failed": "Needs attention",
          "cancelled": "Cancelled"}
AVATAR_COLOURS = ("#1877f2", "#e4405f", "#0a66c2", "#2e7d32", "#8e24aa", "#ef6c00",
                  "#00838f", "#5d4037")
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August",
          "September", "October", "November", "December")
DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")

_ICON = {
    "like": '<path d="M7 10v11H3V10h4zm2 11h8.3a2 2 0 0 0 2-1.6l1.4-7A2 2 0 0 0 18.7 10H14l'
            '.7-3.6A2 2 0 0 0 12.8 4L9 10v11z"/>',
    "comment": '<path d="M4 4h16v12H8l-4 4V4z" fill="none" stroke="currentColor" '
               'stroke-width="2" stroke-linejoin="round"/>',
    "share": '<path d="M14 5l7 7-7 7v-4c-5 0-8 1.5-10 5 .5-5 3-10 10-11V5z" fill="none" '
             'stroke="currentColor" stroke-width="2" stroke-linejoin="round"/>',
    "heart": '<path d="M12 20s-7-4.4-9-8.6C1.6 8.3 3.6 5 6.8 5c2 0 3.5 1.1 4.2 2.4h2'
             'C13.7 6.1 15.2 5 17.2 5c3.2 0 5.2 3.3 3.8 6.4C19 15.6 12 20 12 20z" '
             'fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round"/>',
    "send": '<path d="M3 11l18-8-8 18-2-8-8-2z" fill="none" stroke="currentColor" '
            'stroke-width="2" stroke-linejoin="round"/>',
    "save": '<path d="M6 3h12v18l-6-5-6 5V3z" fill="none" stroke="currentColor" '
            'stroke-width="2" stroke-linejoin="round"/>',
    "repost": '<path d="M4 9V7a2 2 0 0 1 2-2h11l-3-3M20 15v2a2 2 0 0 1-2 2H7l3 3" '
              'fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" '
              'stroke-linejoin="round"/>',
    "views": '<path d="M5 20V12M10 20V6M15 20v-9M20 20V9" fill="none" stroke="currentColor" '
             'stroke-width="2" stroke-linecap="round"/>',
    "dots": '<circle cx="5" cy="12" r="1.8"/><circle cx="12" cy="12" r="1.8"/>'
            '<circle cx="19" cy="12" r="1.8"/>',
    "globe": '<circle cx="12" cy="12" r="9" fill="none" stroke="currentColor" '
             'stroke-width="2"/><path d="M3 12h18M12 3c3 3 3 15 0 18M12 3c-3 3-3 15 0 18" '
             'fill="none" stroke="currentColor" stroke-width="1.6"/>',
}


def _icon(name, size=20):
    return ('<svg class="smock-i" width="%d" height="%d" viewBox="0 0 24 24" '
            'fill="currentColor" aria-hidden="true">%s</svg>' % (size, size, _ICON.get(name, "")))


def _e(value):
    return html.escape(str(value or ""), quote=True)


def caption_html(text):
    """Escaped caption with line breaks, and hashtags/mentions/links in link colour."""
    safe = _e(text)
    safe = re.sub(r"(https?://[^\s<]+)", r'<span class="smock-tag">\1</span>', safe)
    safe = re.sub(r"(^|[\s(])([#@][\w.]+)", r'\1<span class="smock-tag">\2</span>', safe,
                  flags=re.UNICODE)
    return safe.replace("\r\n", "\n").replace("\n", "<br>")


def _handle(name):
    return re.sub(r"[^a-z0-9_.]", "", (name or "").lower().replace(" ", "")) or "yourbusiness"


def _when(local):
    """``datetime`` -> ('Wed 9 December', '2:00 PM') without platform strftime quirks."""
    if not local:
        return "", ""
    hour = local.hour % 12 or 12
    return ("%s %d %s" % (DAYS[local.weekday()], local.day, MONTHS[local.month - 1]),
            "%d:%02d %s" % (hour, local.minute, "AM" if local.hour < 12 else "PM"))


def _avatar(name, cls="smock-avatar"):
    letter = (name or "?").strip()[:1].upper() or "?"
    colour = AVATAR_COLOURS[sum(map(ord, name or "?")) % len(AVATAR_COLOURS)]
    return '<span class="%s" style="background:%s">%s</span>' % (cls, colour, _e(letter))


def _media(post, cls="smock-media", empty=""):
    items = post.get("media") or []
    if not items:
        return ('<div class="%s smock-missing">%s</div>' % (cls, _e(empty))) if empty else ""
    first = items[0]
    url = str(first.get("url") or "")
    if not url.startswith(("https://", "http://", "/")):
        return ""
    more = ('<span class="smock-more">+%d</span>' % (len(items) - 1)) if len(items) > 1 else ""
    if str(first.get("type") or "").startswith("video/"):
        return ('<div class="%s"><video src="%s" muted playsinline preload="metadata">'
                '</video><span class="smock-play">&#9654;</span>%s</div>'
                % (cls, _e(url), more))
    return ('<div class="%s"><img src="%s" alt="%s" loading="lazy">%s</div>'
            % (cls, _e(url), _e(first.get("alt")), more))


def _actions(*pairs):
    return '<div class="smock-actions">%s</div>' % "".join(
        '<span>%s%s</span>' % (_icon(icon, 18), (" " + _e(text)) if text else "")
        for icon, text in pairs)


# ---------------------------------------------------------------------------
# One renderer per feed
# ---------------------------------------------------------------------------
def _facebook(post, name, day, time):
    return (
        '<div class="smock smock-fb">'
        '<div class="smock-head">%s<div class="smock-who"><b>%s</b>'
        '<small>%s at %s &middot; %s</small></div>%s</div>'
        '<div class="smock-text">%s</div>%s'
        '<div class="smock-counts"><span class="smock-react">&#128077;</span> 0</div>'
        '%s</div>'
        % (_avatar(name), _e(name), _e(day), _e(time), _icon("globe", 12), _icon("dots"),
           caption_html(post["caption"]), _media(post),
           _actions(("like", "Like"), ("comment", "Comment"), ("share", "Share"))))


def _instagram(post, name, day, time):
    handle = _handle(name)
    tall = post.get("post_type") in ("reel", "story")
    return (
        '<div class="smock smock-ig">'
        '<div class="smock-head"><span class="smock-ring">%s</span><div class="smock-who">'
        '<b>%s</b></div>%s</div>%s'
        '<div class="smock-actions smock-ig-actions"><span>%s%s%s</span><span>%s</span></div>'
        '<div class="smock-text"><b>%s</b> %s</div>'
        '<small class="smock-date">%s</small></div>'
        % (_avatar(name), _e(handle), _icon("dots"),
           _media(post, "smock-media smock-%s" % ("tall" if tall else "square"),
                  "Instagram needs an image or video"),
           _icon("heart", 24), _icon("comment", 24), _icon("send", 24), _icon("save", 24),
           _e(handle), caption_html(post["caption"]), _e(day)))


def _linkedin(post, name, day, time):
    return (
        '<div class="smock smock-li">'
        '<div class="smock-head">%s<div class="smock-who"><b>%s</b><small>Followers</small>'
        '<small>%s &middot; %s</small></div>%s</div>'
        '<div class="smock-text">%s</div>%s%s</div>'
        % (_avatar(name, "smock-avatar smock-avatar-sq"), _e(name), _e(time),
           _icon("globe", 12), _icon("dots"), caption_html(post["caption"]), _media(post),
           _actions(("like", "Like"), ("comment", "Comment"), ("repost", "Repost"),
                    ("send", "Send"))))


def _short_feed(post, name, day, time):
    """X, Threads and Bluesky share the same short-post layout."""
    network = post.get("network")
    handle = _handle(name)
    limit = {"twitter": 280, "threads": 500, "bluesky": 300}.get(network, 0)
    count = len(post.get("caption") or "")
    meter = ('<small class="smock-count%s">%d / %d</small>'
             % (" smock-over" if limit and count > limit else "", count, limit)) if limit else ""
    return (
        '<div class="smock smock-short smock-%s">'
        '<div class="smock-row">%s<div class="smock-body"><div class="smock-who-line"><b>%s</b>'
        ' <small>@%s &middot; %s</small></div>'
        '<div class="smock-text">%s</div>%s%s%s</div></div></div>'
        % (_e(network), _avatar(name), _e(name), _e(handle), _e(day.split(" ", 1)[-1]),
           caption_html(post["caption"]), _media(post, "smock-media smock-rounded"),
           _actions(("comment", ""), ("repost", ""), ("heart", ""), ("views", "")), meter))


def _tiktok(post, name, day, time):
    return (
        '<div class="smock smock-tt">%s<div class="smock-tt-side">%s<span>%s</span>'
        '<span>%s</span><span>%s</span></div><div class="smock-tt-text"><b>@%s</b>'
        '<div>%s</div></div></div>'
        % (_media(post, "smock-media smock-tall", "TikTok needs a video"), _avatar(name),
           _icon("heart", 30), _icon("comment", 30), _icon("share", 30), _e(_handle(name)),
           caption_html(post["caption"])))


def _google(post, name, day, time):
    return (
        '<div class="smock smock-gb">'
        '<div class="smock-head">%s<div class="smock-who"><b>%s</b><small>Google Business '
        'Profile update &middot; %s</small></div></div>%s'
        '<div class="smock-text">%s</div><div class="smock-gb-cta">Learn more</div></div>'
        % (_avatar(name), _e(name), _e(day), _media(post), caption_html(post["caption"])))


def _pinterest(post, name, day, time):
    lines = (post.get("caption") or "").strip().split("\n", 1)
    return (
        '<div class="smock smock-pin">%s<div class="smock-pin-save">Save</div>'
        '<div class="smock-text"><b>%s</b><div>%s</div></div>'
        '<div class="smock-head">%s<div class="smock-who"><small>%s</small></div></div></div>'
        % (_media(post, "smock-media smock-pin-img", "Pinterest needs an image"),
           _e(lines[0][:100]), caption_html(lines[1] if len(lines) > 1 else ""),
           _avatar(name), _e(name)))


def _youtube(post, name, day, time):
    return (
        '<div class="smock smock-yt">%s<div class="smock-row">%s<div class="smock-body">'
        '<div class="smock-text">%s</div><small>%s &middot; %s</small></div></div></div>'
        % (_media(post, "smock-media smock-wide", "YouTube needs a video"), _avatar(name),
           caption_html(post["caption"]), _e(name), _e(day)))


RENDERERS = {"facebook": _facebook, "instagram": _instagram, "linkedin": _linkedin,
             "twitter": _short_feed, "threads": _short_feed, "bluesky": _short_feed,
             "tiktok": _tiktok, "google": _google, "pinterest": _pinterest,
             "youtube": _youtube}


def card(post, name, local=None):
    """One post drawn as it appears on its network. ``local`` is the client-zone time."""
    day, time = _when(local)
    render = RENDERERS.get(post.get("network"), _facebook)
    return render(post, name or "Your business", day, time)


def document(title, posts, names, zone_name="", locals_=None):
    """A full HTML page of mockups, for Studio's sandboxed preview frame."""
    locals_ = locals_ or {}
    blocks = []
    for post in posts:
        local = locals_.get(post["id"])
        day, time = _when(local)
        network = post.get("network")
        label = "%s &middot; %s%s" % (
            _e(LABELS.get(network, network)), _e(("%s, %s" % (day, time)) if day else ""),
            (" " + _e(zone_name)) if zone_name and day else "")
        if post.get("variant_label"):
            label += " &middot; Version %s" % _e(post["variant_label"])
        status = STATUS.get(post.get("status"), post.get("status") or "")
        blocks.append(
            '<section class="smock-slot"><div class="smock-label"><span>%s</span>'
            '<span class="smock-status smock-st-%s">%s</span></div>%s%s</section>'
            % (label, _e(post.get("status")), _e(status),
               card(post, names.get(network) or names.get("") or "", local),
               ('<p class="smock-problem">%s</p>' % _e(post["error"]))
               if post.get("error") else ""))
    if not blocks:
        blocks.append('<p class="smock-empty">No posts in this plan yet.</p>')
    return (
        "<!DOCTYPE html><html><head><meta charset=\"utf-8\">"
        "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">"
        "<title>%s</title><style>%s%s</style></head><body class=\"smock-page\">"
        "<header class=\"smock-title\"><h1>%s</h1><p>How each post will look when it goes "
        "out. Approve them on Social posts.</p></header>%s</body></html>"
        % (_e(title), PAGE_CSS, CSS, _e(title), "".join(blocks)))


def local_moment(stamp, zone):
    if not stamp:
        return None
    try:
        return datetime.datetime.strptime(stamp, "%Y-%m-%d %H:%M:%S").replace(
            tzinfo=datetime.timezone.utc).astimezone(zone)
    except ValueError:
        return None


PAGE_CSS = """
body.smock-page{margin:0;padding:24px 16px 48px;background:#eef0f3;
font-family:-apple-system,"Segoe UI",Roboto,Helvetica,Arial,sans-serif;color:#1c1e21}
.smock-title{max-width:520px;margin:0 auto 20px}
.smock-title h1{font-size:20px;margin:0 0 4px}
.smock-title p{margin:0;color:#65676b;font-size:14px}
.smock-slot{max-width:520px;margin:0 auto 28px}
.smock-label{display:flex;justify-content:space-between;gap:8px;font-size:13px;
color:#444;margin:0 4px 8px;font-weight:600}
.smock-status{font-weight:500;color:#65676b}
.smock-st-failed{color:#c62828}.smock-st-scheduled,.smock-st-published{color:#2e7d32}
.smock-problem{color:#c62828;font-size:13px;margin:8px 4px 0}
.smock-empty{text-align:center;color:#65676b}
"""

CSS = """
.smock{background:#fff;border-radius:10px;box-shadow:0 1px 3px rgba(0,0,0,.14);
overflow:hidden;font-family:-apple-system,"Segoe UI",Roboto,Helvetica,Arial,sans-serif;
color:#1c1e21;font-size:15px;line-height:1.35;text-align:left;max-width:520px;
position:relative}
.smock *{box-sizing:border-box}
.smock .smock-i{flex:none;vertical-align:middle}
.smock-head{display:flex;align-items:center;gap:10px;padding:12px 14px}
.smock-head>.smock-i:last-child{margin-left:auto;color:#65676b}
.smock-who{display:flex;flex-direction:column;min-width:0}
.smock-who b{font-size:15px}
.smock-who small{color:#65676b;font-size:12.5px;display:flex;align-items:center;gap:4px}
.smock-avatar{width:40px;height:40px;border-radius:50%;display:inline-flex;flex:none;
align-items:center;justify-content:center;color:#fff;font-weight:700;font-size:17px}
.smock-avatar-sq{border-radius:6px;width:48px;height:48px}
.smock-text{padding:0 14px 12px;white-space:normal;word-wrap:break-word}
.smock-tag{color:#1d6fe0}
.smock-media{position:relative;background:#000;display:block}
.smock-media img,.smock-media video{display:block;width:100%;max-height:540px;object-fit:cover}
.smock-square img,.smock-square video{aspect-ratio:1/1;height:auto;max-height:none}
.smock-tall img,.smock-tall video{aspect-ratio:9/16;max-height:none}
.smock-wide img,.smock-wide video{aspect-ratio:16/9}
.smock-missing{background:#f0f2f5;color:#8a8d91;padding:60px 16px;text-align:center;
font-size:14px;border:2px dashed #d0d4d9}
.smock-more{position:absolute;right:10px;top:10px;background:rgba(0,0,0,.6);color:#fff;
border-radius:12px;padding:2px 9px;font-size:13px}
.smock-play{position:absolute;left:50%;top:50%;transform:translate(-50%,-50%);color:#fff;
font-size:44px;text-shadow:0 2px 8px rgba(0,0,0,.5)}
.smock-actions{display:flex;justify-content:space-around;border-top:1px solid #e4e6eb;
margin:0 12px;padding:6px 0;color:#65676b;font-size:14px;font-weight:600}
.smock-actions span{display:inline-flex;align-items:center;gap:6px;padding:4px 8px}
.smock-counts{padding:8px 14px;color:#65676b;font-size:13.5px}
.smock-react{display:inline-block;background:#1877f2;border-radius:50%;width:18px;
height:18px;font-size:10px;line-height:18px;text-align:center}
.smock-fb .smock-media{margin-top:2px}
/* Instagram */
.smock-ig{border-radius:8px}
.smock-ig .smock-head{padding:10px 12px}
.smock-ring{padding:2px;border-radius:50%;
background:linear-gradient(45deg,#f9ce34,#ee2a7b,#6228d7);display:inline-flex}
.smock-ring .smock-avatar{width:32px;height:32px;font-size:14px;border:2px solid #fff}
.smock-ig .smock-who b{font-size:14px}
.smock-ig-actions{justify-content:space-between;border:0;margin:0;padding:8px 6px 4px;
color:#262626}
.smock-ig-actions span{gap:12px}
.smock-ig .smock-text{padding:0 12px 4px;font-size:14px}
.smock-date{display:block;padding:2px 12px 12px;color:#8e8e8e;font-size:11px;
text-transform:uppercase;letter-spacing:.2px}
/* LinkedIn */
.smock-li .smock-who small{font-size:12px}
.smock-li .smock-text{font-size:14px}
.smock-li .smock-actions{font-size:13px}
/* X, Threads, Bluesky */
.smock-short{border-radius:0;border:1px solid #eff3f4;box-shadow:none;max-width:560px}
.smock-row{display:flex;gap:10px;padding:12px 14px}
.smock-body{flex:1;min-width:0}
.smock-who-line{font-size:15px}
.smock-who-line small{color:#536471;font-size:14px}
.smock-short .smock-text{padding:2px 0 10px}
.smock-rounded img,.smock-rounded video{max-height:380px}
.smock-rounded{border-radius:16px;overflow:hidden;border:1px solid #cfd9de;margin-bottom:6px}
.smock-short .smock-actions{border:0;margin:0;padding:4px 0;justify-content:space-between;
color:#536471}
.smock-count{display:block;text-align:right;color:#536471;font-size:12px}
.smock-over{color:#c62828;font-weight:700}
.smock-twitter .smock-tag{color:#1d9bf0}.smock-bluesky .smock-tag{color:#1185fe}
/* TikTok */
.smock-tt{background:#000;color:#fff;max-width:340px;border-radius:14px}
.smock-tt .smock-missing{background:#161616;border-color:#333;color:#999;padding:160px 16px}
.smock-tt-side{position:absolute;right:10px;bottom:90px;display:flex;flex-direction:column;
align-items:center;gap:18px;color:#fff}
.smock-tt-text{position:absolute;left:0;right:56px;bottom:0;padding:14px;font-size:14px;
background:linear-gradient(transparent,rgba(0,0,0,.65))}
.smock-tt-text>div{max-height:5.4em;overflow:hidden}
.smock-tt .smock-tag{color:#fff;font-weight:700}
/* Google Business Profile */
.smock-gb{border:1px solid #dadce0;box-shadow:none;border-radius:8px;
font-family:Roboto,Arial,sans-serif}
.smock-gb .smock-text{padding:12px 14px 4px;font-size:14px;color:#3c4043}
.smock-gb-cta{margin:8px 14px 14px;color:#1a73e8;font-weight:500;font-size:14px}
/* Pinterest */
.smock-pin{border-radius:16px;box-shadow:none;max-width:300px;background:transparent}
.smock-pin-img{border-radius:16px;overflow:hidden}
.smock-pin-save{position:absolute;top:10px;right:10px;background:#e60023;color:#fff;
font-weight:700;border-radius:20px;padding:8px 14px;font-size:14px}
.smock-pin .smock-text{padding:8px 4px 0;font-size:14px}
.smock-pin .smock-head{padding:6px 4px}
.smock-pin .smock-avatar{width:28px;height:28px;font-size:12px}
/* YouTube */
.smock-yt{box-shadow:none;background:transparent;max-width:560px}
.smock-yt .smock-wide{border-radius:12px;overflow:hidden}
.smock-yt .smock-row{padding:10px 0}
.smock-yt .smock-text{padding:0;font-weight:600}
.smock-yt small{color:#606060;font-size:13px}
"""
