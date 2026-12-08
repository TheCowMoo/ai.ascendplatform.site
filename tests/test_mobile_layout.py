r"""Phones: the console fits a 360px screen.

Run: .\venv\Scripts\python.exe tests\test_mobile_layout.py

Static checks on admin.css and admin.js for the bugs found at 360-390px: form fields
under 16px (iPhone zooms in and stays zoomed), tables whose buttons sat off the right
edge, auto-fill grids with a minimum column wider than a phone, popups that could not
scroll, the current top tab cut off, and long buttons running out of their card.
"""

import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILED = []


def check(name, ok):
    print(("ok   " if ok else "FAIL ") + name)
    if not ok:
        FAILED.append(name)


def read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as handle:
        return handle.read()


def media_blocks(css, width):
    """The text of every ``@media (max-width: <width>px)`` block."""
    blocks = []
    for match in re.finditer(r"@media \(max-width: %dpx\) \{" % width, css):
        depth, i = 1, match.end()
        while depth and i < len(css):
            depth += {"{": 1, "}": -1}.get(css[i], 0)
            i += 1
        blocks.append(css[match.end():i])
    return "\n".join(blocks)


def main():
    css = read("admin", "admin.css")
    js = read("admin", "admin.js")
    phone = media_blocks(css, 720)
    small = media_blocks(css, 600)

    check("form fields are 16px on phones (no iPhone zoom)",
          re.search(r"select, textarea \{ font-size: 16px; \}", phone) is not None)
    check("tables stack into cards on phones", "table.table.stack thead { display: none; }"
          in phone and "content: attr(data-label)" in phone)
    check("row buttons sit in view in a stacked row",
          "table.table.stack td.row-actions" in phone)
    check("admin.js labels every table cell for the stacked view",
          "function stackTables()" in js and "setAttribute('data-label'" in js
          and "MutationObserver" in js)

    wide = [m.group(0) for m in re.finditer(r"minmax\((\d+)px, 1fr\)", css)
            if int(m.group(1)) >= 240 and "repeat(auto-f" in
            css[max(0, m.start() - 40):m.start()]]
    check("no auto-fill grid has a minimum column wider than a phone %s" % wide, not wide)

    check("a tall popup scrolls instead of losing its top",
          re.search(r"\.modal-backdrop \{[^}]*overflow-y: auto", css) is not None)
    check("popups use the visible height on iPhone", "@supports (height: 100dvh)" in css)
    check("the current top tab scrolls into view", "section-tab.active" in js
          and "has-more" in js and ".section-tabs.has-more" in phone)
    check("long buttons wrap inside their card on small phones",
          ".btn { white-space: normal; max-width: 100%" in small)
    check("number tiles are two to a row on small phones",
          ".stats-grid, .kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr))"
          in small)
    check("the Phone view toggle hides on a phone", ".studio-width-toggle { display: none; }"
          in small and "studio-width-toggle" in js)
    check("the page still says width=device-width",
          'name="viewport" content="width=device-width' in read("admin", "index.html"))

    if FAILED:
        print("\n%d FAILED" % len(FAILED))
        sys.exit(1)
    print("\nmobile layout: all passed")


if __name__ == "__main__":
    main()
