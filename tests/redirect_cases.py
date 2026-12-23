"""The site, its config and the cases that tests/tlsweb_redirects.py and tests/h2_redirects.py share (REDIRECTS-PLAN.md)."""
import os, shutil, subprocess

CONF = """root /srv/site
location /docs /srv/docs
redirect /old-page 301 /new-page
redirect /about 302 /about/
redirect /blog/* 301 /news/*
redirect /blog/2019/* 308 /archive/*
redirect /blog/2019/best 303 /best-of
redirect /shop/* 302 /closed
redirect /caf%C3%A9 302 /menu
redirect /a%2Cb 302 /comma
redirect /seven 307 https://shop.example.org:8444/seven
redirect /plainhttp/* 302 http://old.example.net/x/*
redirect /has-query 302 /q?lang=en
redirect /drop-query 302 /clean?
redirect /drop-all/* 302 https://example.org/*?
redirect /here.txt 302 /moved-file
redirect /folder/* 302 /moved-folder/*
redirect /docs/gone.txt 302 /docs/kept.txt
redirect /name 302 https://example.org

host www.example.org old.example.net
redirect /* 301 https://example.org/*

host *.w.example.com
redirect /* 302 https://w.example.com/*
redirect /exact 302 /elsewhere

host a.example.com
root /srv/a
"""

FILES = {"site/index.html": b"default index\n", "site/here.txt": b"a file under a redirect\n", "site/kept.txt": b"kept\n",
         "site/older": b"older\n", "site/folder/x.txt": b"in the folder\n", "site/sub/index.html": b"sub index\n",
         "docs/gone.txt": b"gone\n", "docs/kept.txt": b"docs kept\n", "a/old-page": b"another site's page\n"}

D, W, O, X, A = "localhost", "www.example.org", "old.example.net", "b.w.example.com", "a.example.com"
RAW = "[]|\\^`{}"
ENC = "%5B%5D%7C%5C%5E%60%7B%7D"

# (host, target, status, Location or None, a body or None)
CASES = [
    (D, "/old-page", 301, "/new-page"), (D, "/old%2Dpage", 301, "/new-page"), (D, "/%6fld-page", 301, "/new-page"),
    (D, "/old-page/", 404, None), (D, "/Old-page", 404, None), (D, "/old-pages", 404, None), (D, "/old-page/x", 404, None),
    (D, "/about", 302, "/about/"), (D, "/about/", 404, None),
    (D, "/blog", 301, "/news"), (D, "/blog/", 301, "/news/"), (D, "/blog/x", 301, "/news/x"), (D, "/blog/x/y/", 301, "/news/x/y/"),
    (D, "/blogs", 404, None), (D, "/b%6cog/x", 301, "/news/x"),
    (D, "/blog/2019", 308, "/archive"), (D, "/blog/2019/a", 308, "/archive/a"), (D, "/blog/2019/best", 303, "/best-of"),
    (D, "/blog/2019/best/", 308, "/archive/best/"), (D, "/blog/2019/best/x", 308, "/archive/best/x"), (D, "/blog/20199", 301, "/news/20199"),
    # The rest of the path goes as it came.
    (D, "/blog/a%2Cb,c%20d%C3%A9", 301, "/news/a%2Cb,c%20d%C3%A9"), (D, "/blog/a%3Fb%23c", 301, "/news/a%3Fb%23c"),
    (D, "/shop", 302, "/closed"), (D, "/shop/a/b", 302, "/closed"), (D, "/caf%c3%a9", 302, "/menu"), (D, "/caf%C3%A9", 302, "/menu"),
    (D, "/a,b", 302, "/comma"), (D, "/a%2cb", 302, "/comma"),
    (D, "/seven", 307, "https://shop.example.org:8444/seven"), (D, "/plainhttp/a/b", 302, "http://old.example.net/x/a/b"),
    (D, "/name", 302, "https://example.org/"), (D, "/name?a=1", 302, "https://example.org/?a=1"),
    # The query.
    (D, "/old-page?a=1&b=2", 301, "/new-page?a=1&b=2"), (D, "/old-page?", 301, "/new-page"), (D, "/blog/x?utm=1", 301, "/news/x?utm=1"),
    (D, "/old-page?q=" + RAW, 301, "/new-page?q=" + ENC), (D, "/old-page?a=%5b%0d%0aX:%20y", 301, "/new-page?a=%5b%0d%0aX:%20y"),
    (D, "/old-page?a=b?c", 301, "/new-page?a=b?c"),
    (D, "/has-query", 302, "/q?lang=en"), (D, "/has-query?p=2", 302, "/q?lang=en&p=2"), (D, "/has-query?", 302, "/q?lang=en"),
    (D, "/drop-query?p=2", 302, "/clean"), (D, "/drop-all/z?p=2", 302, "https://example.org/z"),
    # Over what is there, and its neighbours.
    (D, "/here.txt", 302, "/moved-file"), (D, "/folder", 302, "/moved-folder"), (D, "/folder/x.txt", 302, "/moved-folder/x.txt"),
    (D, "/docs/gone.txt", 302, "/docs/kept.txt"), (D, "/docs/kept.txt", 200, None), (D, "/kept.txt", 200, None), (D, "/older", 200, None),
    (D, "/", 200, None), (D, "/sub", 301, "/sub/"),
    # What the filter refuses is never redirected.
    (D, "/blog//evil.example", 404, None), (D, "//evil.example/blog", 404, None), (D, "/blog/%2fevil.example", 404, None),
    (D, "/blog/%5cevil.example", 404, None), (D, "/blog/%2e%2e/x", 404, None), (D, "/blog/.env", 404, None), (D, "/blog/%00", 404, None),
    (D, "/blog/%0d%0aX:y", 404, None),
    # Sites that only redirect.
    (W, "/", 301, "https://example.org/"), (W, "/a/b?c=" + RAW, 301, "https://example.org/a/b?c=" + ENC), (O, "/x/", 301, "https://example.org/x/"),
    (W, "/old-page", 301, "https://example.org/old-page"), (W, "/.env", 404, None), (W, "//x", 404, None), (W, "/index.php", 301, "https://example.org/index.php"),
    (X, "/p", 302, "https://w.example.com/p"), (X, "/exact", 302, "/elsewhere"),
    # One site's lines never act on another's.
    (A, "/old-page", 200, None), (A, "/blog/x", 404, None), ("c.example.org", "/old-page", 421, None), ("example.org", "/", 421, None),
]


def setup(text=CONF):
    assert os.path.exists("/.dockerenv") or os.environ.get("RATTLE_THROWAWAY") == "1", "run in a throwaway container"
    shutil.rmtree("/srv", ignore_errors=True)
    for name, b in FILES.items():
        p = "/srv/" + name
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as f: f.write(b)
    conf(text)


def conf(text):
    os.makedirs("/config", exist_ok=True)
    with open("/config/rattle.conf", "w") as f: f.write(text)


# The lines of the default site and of the hosts the other way round: the same answers (R8).
def shuffled():
    out, block = [], []
    for l in CONF.split("\n"):
        if l.startswith("redirect"): block.append(l)
        else: out += block[::-1]; block = []; out.append(l)
    return "\n".join(out + block[::-1])
