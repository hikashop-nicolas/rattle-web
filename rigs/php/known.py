"""The differences between nginx and tlsweb that are intended: compare.py allows these and no others.

Used only when one front is the slot (tlsweb) and the other is not. A rule names cases (fnmatch patterns), exactly
what may differ, both values, and the decision behind it (PHP-PLAN.md D and O numbers, or STATIC-PLAN.md where said).
A value is None (absent), "*" (anything present) or the exact value after normalisation. A reply that differs in any
other way fails the run, and so does a rule that no case used in a full run: a list that is out of date is an error.
"""
import fnmatch
import re

STATIC_FILES = ["*/static-get", "*/static-head", "*/static-query", "*/static-encoded", "*/static-if-none-match-other",
                "*/static-range-first", "*/static-range-suffix", "*/static-if-range-etag"]
IMAGES = ["*/image-get", "*/image-range", "wp/rest-media-file", "joomla/api-media-file"]
LINES = ["*/lines-*"]
OWN_PAGES = ["*/redirect-dir-no-slash", "*/redirect-dir-query", "*/static-missing", "*/static-range-unsatisfiable"]
NOT_MODIFIED = ["*/static-if-none-match", "*/static-if-modified-since"]

# id, cases, {what: (nginx, tlsweb)}, why. "what" is "status", "body" or a header name. The body rule is the name of a
# function below, or "*" when the two bodies are different pages.
KNOWN = [
    ("file-headers", STATIC_FILES + IMAGES + LINES + ["wp/readme-static"],
     {"cache-control": (None, "no-cache"), "x-content-type-options": (None, "nosniff")},
     "tlsweb's files ask the client to revalidate unless a header line says otherwise, and forbid type guessing (STATIC-PLAN.md D6)"),
    ("css-charset", STATIC_FILES, {"content-type": ("text/css", "text/css; charset=utf-8")},
     "tlsweb names the charset of text files (STATIC-PLAN.md D6)"),
    ("js-type", ["wp/lines-script"], {"content-type": ("application/javascript", "text/javascript; charset=utf-8")},
     "tlsweb names JavaScript as RFC 9239 does"),
    ("html-charset", ["wp/readme-static"], {"content-type": ("text/html", "text/html; charset=utf-8")},
     "tlsweb names the charset of text files (STATIC-PLAN.md D6)"),
    ("not-modified", NOT_MODIFIED, {"cache-control": (None, "no-cache"), "last-modified": ("<NOW>", None)},
     "a 304 carries the Cache-Control of the 200 and the ETag; Last-Modified is optional then (RFC 9110 15.4.5)"),
    ("own-pages", OWN_PAGES, {"cache-control": (None, "no-store"), "content-type": ("text/html", "text/plain")},
     "each server's own short page for a 301, a 404 and a 416"),
    ("moved-pages", ["*/moved-*"], {"content-type": ("text/html", "text/plain")},
     "each server's own short page for a configured redirect (REDIRECTS-PLAN.md R13)"),
    ("dot-segments", ["wp/dot-segments"],
     {"status": (200, 404), "accept-ranges": ("bytes", None), "cache-control": ("max-age=2592000", "no-store"),
      "content-type": ("text/html", "text/plain"), "etag": ("<etag present>", None), "last-modified": ("<NOW>", None),
      "x-frame-options": ("SAMEORIGIN", None), "referrer-policy": ("strict-origin-when-cross-origin", None), "body": "*"},
     "a path with . or .. is a 404 (settled 2026-12-21, STATIC-PLAN.md D3); browsers resolve them before sending; it is refused before the site's header lines are read"),
    ("lines-416", ["*/static-range-unsatisfiable"],
     {"cache-control": (["max-age=2592000"] * 2, "no-store"), "x-frame-options": (["SAMEORIGIN"] * 2, "SAMEORIGIN"),
      "referrer-policy": (["strict-origin-when-cross-origin"] * 2, "strict-origin-when-cross-origin")},
     "nginx sends the fields of add_header twice on its 416, the caching one too; tlsweb once (field-once, cache-files)"),
    ("static-prefix-404", ["wp/404-upload"],
     {"cache-control": ("no-cache, must-revalidate, max-age=0, no-store, private", "no-store"),
      "content-type": ("text/html; charset=UTF-8", "text/plain"), "expires": ("*", None), "link": ("*", None),
      "x-powered-by": ("*", None), "body": "*"},
     "a missing file under a static prefix is the server's own 404, never the front controller (D5)"),
    ("denied-pages", ["*/denied-*"], {"cache-control": (None, "no-store"), "content-type": ("text/html", "text/plain")},
     "each server's own short 403 (ACCESS-PLAN.md A5)"),
    ("server-software", ["wp/admin-permalinks"], {"body": "permalinks"},
     "WordPress shows other advice when SERVER_SOFTWARE is not one it knows (D11 sends rattle-web)"),
]


def permalinks(nginx_body, tlsweb_body):
    """The permalink settings page: for a server it does not know, WordPress puts /index.php in the ready-made choices,
    so that the site's own structure becomes the "custom" one, and leaves out its link to a page about nginx."""
    link = ('<p><a href="https://developer.wordpress.org/advanced-administration/server/web-server/nginx/">'
            "Documentation on Nginx configuration</a>.</p>")

    def plain(s):
        s = s.replace(link, "").replace("wp.localhost/index.php", "wp.localhost").replace('"/index.php/', '"/')
        return re.sub(r"\s*checked='checked'\s*/>|\s*/>", "/>", s)
    return link in nginx_body and link not in tlsweb_body and plain(nginx_body) == plain(tlsweb_body)


BODIES = {"permalinks": permalinks}


def value_ok(want, got):
    """got is a header's value list, a status, or None."""
    if isinstance(got, list):
        got = got[0] if len(got) == 1 else got
    return got is not None if want == "*" else got == want


def explain(name, what, nginx, tlsweb, used):
    """The part of what (differences of one case: "status", "body" or header names) that no rule allows.

    nginx and tlsweb are normalised replies; the ids of the rules that applied are added to used."""
    left = []
    for w in what:
        for rid, cases, allowed, _ in KNOWN:
            if w not in allowed or not any(fnmatch.fnmatch(name, c) for c in cases):
                continue
            if w == "body":
                rule = allowed[w]
                hit = rule == "*" or BODIES[rule](nginx["body"], tlsweb["body"])
            else:
                x, y = [(n["status"] if w == "status" else n["headers"].get(w)) for n in (nginx, tlsweb)]
                hit = value_ok(allowed[w][0], x) and value_ok(allowed[w][1], y)
            if hit:
                used.setdefault(rid, set()).add(name)
                break
        else:
            left.append(w)
    return left


def known_status(name):
    """tlsweb's status for a case where it is known to differ from what the case expects, else None."""
    for _, cases, allowed, _ in KNOWN:
        if "status" in allowed and any(fnmatch.fnmatch(name, c) for c in cases):
            return allowed["status"][1]
    return None


def unused(used, names):
    """Rules that found nothing although their cases ran: out of date."""
    return [rid for rid, cases, _, _ in KNOWN
            if rid not in used and any(fnmatch.fnmatch(n, c) for n in names for c in cases)]
