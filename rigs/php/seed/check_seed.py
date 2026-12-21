#!/usr/bin/env python3
"""Checks the seeded sites on nginx-a: public content is there, hidden content is not."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import riglib  # noqa: E402

ADDR = riglib.front_addr("nginx-a")
fails = []


def get(site, path):
    return riglib.request(ADDR, riglib.SITES[site], "GET", path)


def check(site, path, status, has=(), lacks=()):
    r = get(site, path)
    t = r.text()
    if r.status != status:
        fails.append(f"{site} {path}: status {r.status}, wanted {status}")
    for s in has:
        if s not in t:
            fails.append(f"{site} {path}: missing {s!r}")
    for s in lacks:
        if s in t:
            fails.append(f"{site} {path}: shows {s!r}")


SECRETS = ("Draft Secret", "Scheduled Secret")
check("wp", "/", 200, has=("A Guide",), lacks=SECRETS)
check("wp", "/hello-rig/", 200, has=("First comment on the rig.", "rig-sample"))
check("wp", "/draft-secret/", 404, lacks=SECRETS)
check("wp", "/scheduled-secret/", 404, lacks=SECRETS)
check("wp", "/members-only/", 200, has=("post-password",), lacks=("Members Only: sample text",))
check("wp", "/feed/", 200, has=("Hello Rig",), lacks=SECRETS + ("Members Only: sample text",))
check("wp", "/?s=Secret", 200, lacks=SECRETS)
check("wp", "/wp-json/wp/v2/posts?search=Secret", 200, lacks=SECRETS)
check("wp", "/category/news/", 200, has=("Third News",))
check("wp", "/about/team/", 200, has=("The team page.",))

check("joomla", "/", 200, has=("Hello Rig",), lacks=SECRETS)
check("joomla", "/news", 200, has=("Third News",), lacks=SECRETS + ("Registered Only: sample",))
check("joomla", "/news?format=feed&type=rss", 200, has=("Third News",), lacks=SECRETS)
check("joomla", "/about", 200, has=("About: sample text",))
check("joomla", "/images/rig/sample.png", 200)
check("joomla", "/component/finder/search?q=Secret", 200, lacks=SECRETS)

if fails:
    print("seed check failed:\n  " + "\n  ".join(fails))
    sys.exit(1)
print("seed check: public content shown, drafts, scheduled and protected content hidden")
