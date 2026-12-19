"""Sample data on empty pages: always labelled, only when nothing is collected.

Analytics, Google search (Search Console), the page-on-Google status and the Lighthouse
speed scores show a preview when a client has no data yet, so the page is never a dead
end. Pinned here: every sample is drawn inside the labelled ``sampleBlock``; it appears
only on the empty branches; a real speed check removes it; and sample numbers exist
only in the browser (no sample value is in any Python module the AI can read).
"""

import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILED = []


def check(name, got, want):
    ok = got == want
    print("%s %s" % ("ok  " if ok else "FAIL", name))
    if not ok:
        print("     got %r, want %r" % (got, want))
        FAILED.append(name)


def read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as handle:
        return handle.read()


def function_body(source, name):
    """The text of ``function name(...) { ... }`` by brace matching."""
    start = source.index("function %s(" % name)
    depth, i = 0, source.index("{", start)
    for j in range(i, len(source)):
        if source[j] == "{":
            depth += 1
        elif source[j] == "}":
            depth -= 1
            if depth == 0:
                return source[start:j + 1]
    raise AssertionError("unbalanced %s" % name)


def main():
    console = read("admin", "admin.js")
    seo = read("admin", "views", "seo.js")
    css = read("admin", "admin.css")

    block = function_body(console, "sampleBlock")
    check("the sample block carries a visible Sample label",
          'class="sample-tag">Sample<' in block, True)
    check("the sample styles exist",
          all(name in css for name in (".sample-block", ".sample-tag", ".sample-note")), True)

    for source, names in ((console, ("sampleAnalytics", "sampleReports")),
                          (seo, ("sampleSearch", "sampleIndex", "sampleSpeed"))):
        for name in names:
            body = function_body(source, name)
            check("%s is drawn inside the labelled block" % name,
                  bool(re.search(r"var box = sampleBlock\(", body)), True)

    render = function_body(function_body(console, "viewAnalytics"), "render")
    empty_branch = render[render.index("if (!hasTraffic)"):render.index("} else {")]
    check("analytics shows the sample only when there is no traffic",
          ("sampleAnalytics()" in empty_branch, render.count("sampleAnalytics()")), (True, 1))

    check("real visits without Google reports still show what Google Analytics adds",
          ("if (!hasReports()) body.appendChild(sampleReports());" in render,
           "sampleReports()" in empty_branch), (True, False))
    load = function_body(function_body(console, "viewAnalytics"), "load")
    check("analytics shows the sample when no client is chosen",
          "sampleAnalytics()" in load[load.index("if (!workspace)"):load.index("Promise.all")],
          True)

    search = function_body(seo, "renderSearch")
    check("the search sample is drawn when Search Console is not linked",
          "renderConnect(d);\n          body.appendChild(sampleSearch());" in search, True)
    check("and when it is linked but Google has no numbers yet",
          "if (!t) {" in search and search.count("sampleSearch()") == 2, True)
    index = function_body(seo, "renderIndexCheck")
    check("the index sample replaces the checker only when Search Console is not linked",
          index.index("sampleIndex()") < index.index("Is a page on Google?"), True)
    speed = function_body(seo, "renderSpeed")
    check("the speed sample shows only without any real check",
          ("if (!live.length)" in speed,
           "if (!Object.keys(checks).length) box.appendChild(sampleSpeed());" in speed),
          (True, True))
    paint = function_body(seo, "paint")
    check("a real speed check removes the sample", "sample.remove()" in paint, True)

    panel = function_body(console, "ideasPanel")
    check("sample ideas carry the Sample label",
          '<span class="sample-tag">Sample</span>' in panel and
          "var sample = opts.sample || !real.length;" in panel, True)
    check("the analytics sample includes what the AI would suggest",
          "ideasPanel(null" in function_body(function_body(console, "viewAnalytics"),
                                             "sampleAnalytics"), True)
    check("the search sample includes what the AI would suggest",
          "ideasPanel(null" in function_body(seo, "sampleSearch"), True)
    studio = function_body(console, "addStatIdeas")
    check("Studio shows ideas from the numbers, filling the composer only",
          ("loadStatIdeas()" in studio, "box.value = prompt;" in studio,
           "submit" in studio), (True, True, False))
    welcome = function_body(console, "welcome")
    check("both Studio welcomes show them, never while editing a draft",
          (welcome.count("addStatIdeas(card)"), "if (!editing) addStatIdeas(card);" in welcome),
          (2, True))

    leaked = []
    for name in os.listdir(ROOT):
        if name.endswith(".py"):
            text = read(name)
            if "Found, not on Google yet" in text or "sampleSearch" in text:
                leaked.append(name)
    check("sample numbers live only in the browser, never where the AI reads", leaked, [])

    if FAILED:
        print("\n%d FAILED" % len(FAILED))
        raise SystemExit(1)
    print("\nSAMPLE DATA OK - labelled, empty pages only, replaced by real data")


if __name__ == "__main__":
    sys.exit(main())
