"""The requests compare.py replays, in order, against each front.

A case is a dict:
  name      unique, "site/what"
  site      "wp" or "joomla"
  method    default GET
  path      a string formatted with the run's variables ({wp_hello}), or a function of the run
  headers   list of (name, value), values formatted like path
  body      bytes, or a function of the run returning bytes (form, json and multipart helpers below)
  auth      "wp-app" (application password) or "joomla" (Basic) for an Authorization header
  cookies   False to send and keep no cookies (default: the site's cookie jar)
  save      function(run, response) storing variables for later cases
  expect    a status or a tuple of statuses, checked on both fronts
  body_cmp  "ignore" when the front server writes the body itself (its own error pages)

Variables come only from responses of the same front, so each front gets its own ETags,
tokens and ids. Request bodies are never written to the reports (some carry test passwords).
"""
import base64
import json
import os
import re
import sys
import urllib.parse

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "seed"))
from pngmake import gradient_png, noise_png  # noqa: E402

CSS_WP = "/wp-includes/css/dashicons.min.css"
CSS_JO = "/media/system/css/joomla-fontawesome.min.css"
IMG_WP = "/wp-content/uploads/2024/03/rig-sample.png"
IMG_JO = "/images/rig/sample.png"


def form(fields):
    def build(run):
        data = [(k, v.format(**run.vars) if isinstance(v, str) else v) for k, v in
                (fields(run) if callable(fields) else fields)]
        return urllib.parse.urlencode(data).encode()
    return build


def as_json(obj):
    return lambda run: json.dumps(obj(run) if callable(obj) else obj).encode()


BOUNDARY = "----rattle-web-rig-7MA4YWxkTrZu0gW"


def multipart(fields, files):
    """fields: (name, value) with run variables; files: (name, filename, type, bytes)."""
    def build(run):
        out = []
        for k, v in fields:
            out.append(f'--{BOUNDARY}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n'
                       f'{v.format(**run.vars)}\r\n'.encode())
        for k, fn, ct, data in files:
            out.append(f'--{BOUNDARY}\r\nContent-Disposition: form-data; name="{k}"; filename="{fn}"\r\n'
                       f'Content-Type: {ct}\r\n\r\n'.encode() + data + b"\r\n")
        out.append(f"--{BOUNDARY}--\r\n".encode())
        return b"".join(out)
    return build


FORM = [("Content-Type", "application/x-www-form-urlencoded")]
JSON = [("Content-Type", "application/json")]
JAPI = [("Accept", "application/vnd.api+json")]
MULTI = [("Content-Type", f"multipart/form-data; boundary={BOUNDARY}")]


def grab(var, pattern, header=None, group=1):
    """save= helper: a regex on the body (or on a header) into run.vars[var]."""
    def save(run, r):
        text = (r.header(header) or "") if header else r.text()
        m = re.search(pattern, text)
        if m:
            run.vars[var] = m.group(group)
    return save


def grab_json(var, fn):
    def save(run, r):
        try:
            run.vars[var] = fn(json.loads(r.body))
        except (ValueError, KeyError, IndexError, TypeError):
            pass
    return save


def saves(*fns):
    def save(run, r):
        for f in fns:
            f(run, r)
    return save


def location_path(var):
    """Store the path and query of the Location header (to follow a redirect by hand)."""
    def save(run, r):
        loc = r.header("Location")
        if loc:
            u = urllib.parse.urlsplit(loc)
            run.vars[var] = u.path + ("?" + u.query if u.query else "")
    return save


def static_cases(site, prefix, path, img):
    """Conditional requests and ranges on a static file the front serves itself."""
    n = f"{prefix}_css"
    return [
        dict(name=f"{site}/static-get", site=site, path=path, expect=200,
             save=saves(grab(f"{n}_etag", r"(.*)", header="ETag"),
                        grab(f"{n}_lm", r"(.*)", header="Last-Modified"))),
        dict(name=f"{site}/static-head", site=site, method="HEAD", path=path, expect=200),
        dict(name=f"{site}/static-query", site=site, path=path + "?ver=1.2", expect=200),
        dict(name=f"{site}/static-encoded", site=site, path=re.sub(r"/(\w)([^/]*)$", lambda m: "/%%%02X%s" % (
            ord(m.group(1)), m.group(2)), path), expect=200),
        dict(name=f"{site}/static-if-none-match", site=site, path=path, expect=304,
             headers=[("If-None-Match", "{%s_etag}" % n)], body_cmp="ignore"),
        dict(name=f"{site}/static-if-none-match-other", site=site, path=path, expect=200,
             headers=[("If-None-Match", '"not-this-one"')]),
        dict(name=f"{site}/static-if-modified-since", site=site, path=path, expect=304,
             headers=[("If-Modified-Since", "{%s_lm}" % n)], body_cmp="ignore"),
        dict(name=f"{site}/static-range-first", site=site, path=path, expect=206,
             headers=[("Range", "bytes=0-99")]),
        dict(name=f"{site}/static-range-suffix", site=site, path=path, expect=206,
             headers=[("Range", "bytes=-50")]),
        dict(name=f"{site}/static-range-unsatisfiable", site=site, path=path, expect=416,
             headers=[("Range", "bytes=99999999-")], body_cmp="ignore"),
        dict(name=f"{site}/static-if-range-etag", site=site, path=path, expect=206, expect_gzip=200,
             headers=[("Range", "bytes=10-19"), ("If-Range", "{%s_etag}" % n)]),
        dict(name=f"{site}/image-get", site=site, path=img, expect=200),
        dict(name=f"{site}/image-range", site=site, path=img, expect=206,
             headers=[("Range", "bytes=100-1099")]),
        dict(name=f"{site}/static-missing", site=site, path="/missing-file.php", expect=404,
             body_cmp="ignore"),
    ]


SECRET = ("Draft Secret", "Scheduled Secret")

WP = [
    dict(name="wp/rest-hello-id", site="wp", path="/wp-json/wp/v2/posts?slug=hello-rig&_fields=id", expect=200,
         save=grab_json("wp_hello", lambda d: d[0]["id"])),
    # Anonymous pages
    dict(name="wp/home", site="wp", path="/", expect=200),
    dict(name="wp/home-head", site="wp", method="HEAD", path="/", expect=200),
    dict(name="wp/home-page-2", site="wp", path="/page/2/", expect=200),
    dict(name="wp/post", site="wp", path="/hello-rig/", expect=200),
    dict(name="wp/post-head", site="wp", method="HEAD", path="/hello-rig/", expect=200),
    dict(name="wp/page", site="wp", path="/about/", expect=200),
    dict(name="wp/child-page", site="wp", path="/about/team/", expect=200),
    dict(name="wp/page-query", site="wp", path="/contact/?utm_source=rig&x=%2F%20y", expect=200),
    dict(name="wp/page-encoded", site="wp", path="/%61bout/", expect=(200, 301)),
    dict(name="wp/category", site="wp", path="/category/news/", expect=200),
    dict(name="wp/category-page-2", site="wp", path="/category/news/page/2/", expect=200),
    dict(name="wp/tag", site="wp", path="/tag/alpha/", expect=200),
    dict(name="wp/month-archive", site="wp", path="/2024/03/", expect=200),
    dict(name="wp/author", site="wp", path="/author/admin/", expect=200),
    dict(name="wp/search", site="wp", path="/?s=rigmarole", expect=200),
    dict(name="wp/search-none", site="wp", path="/?s=nothing-matches-this", expect=200),
    dict(name="wp/feed-rss", site="wp", path="/feed/", expect=200, save=grab("wp_feed_etag", r"(.*)", header="ETag")),
    # What a feed reader asks: the front's own tag, as it was sent (compressed, it is not PHP's: COMPRESSION-PLAN.md O7).
    dict(name="wp/feed-unchanged", site="wp", path="/feed/", expect=304, headers=[("If-None-Match", "{wp_feed_etag}")]),
    # Another site asks, with and without this visitor's cookies, then the site itself (Z11).
    dict(name="wp/asked-cross-site", site="wp", path="/about/", expect=200, headers=[("Sec-Fetch-Site", "cross-site")]),
    dict(name="wp/asked-cross-site-anonymous", site="wp", path="/about/", expect=200, cookies=False,
         headers=[("Sec-Fetch-Site", "cross-site")]),
    dict(name="wp/asked-same-origin", site="wp", path="/about/", expect=200, headers=[("Sec-Fetch-Site", "same-origin")]),
    dict(name="wp/feed-atom", site="wp", path="/feed/atom/", expect=200),
    dict(name="wp/feed-comments", site="wp", path="/comments/feed/", expect=200),
    dict(name="wp/feed-category", site="wp", path="/category/news/feed/", expect=200),
    dict(name="wp/feed-post-comments", site="wp", path="/hello-rig/feed/", expect=200),
    dict(name="wp/robots", site="wp", path="/robots.txt", expect=200),
    dict(name="wp/sitemap", site="wp", path="/wp-sitemap.xml", expect=200),
    dict(name="wp/sitemap-posts", site="wp", path="/wp-sitemap-posts-post-1.xml", expect=200),
    dict(name="wp/readme-static", site="wp", path="/readme.html", expect=200),
    dict(name="wp/dot-segments", site="wp", path="/wp-includes/../readme.html", expect=200),
    dict(name="wp/wp-content-index", site="wp", path="/wp-content/", expect=200),
    dict(name="wp/config-php-runs-empty", site="wp", path="/wp-config.php", expect=200),
    dict(name="wp/path-info", site="wp", path="/index.php/hello-rig/", expect=(200, 301)),
    # Redirects
    dict(name="wp/redirect-p-id", site="wp", path="/?p={wp_hello}", expect=301),
    dict(name="wp/redirect-no-slash-category", site="wp", path="/category/news", expect=301),
    dict(name="wp/redirect-no-slash-page", site="wp", path="/about/team", expect=301),
    dict(name="wp/redirect-dir-no-slash", site="wp", path="/wp-admin", expect=301, body_cmp="ignore"),
    dict(name="wp/redirect-dir-query", site="wp", path="/wp-admin?a=1&b=%2F%5B%5D", expect=301, body_cmp="ignore"),
    dict(name="wp/redirect-admin-anon", site="wp", path="/wp-admin/", expect=302),
    dict(name="wp/redirect-login-alias", site="wp", path="/login", expect=302),
    # Not found, and what must stay hidden
    dict(name="wp/404-page", site="wp", path="/no-such-page/", expect=404),
    dict(name="wp/404-upload", site="wp", path="/wp-content/uploads/none.png", expect=404),
    dict(name="wp/draft-hidden", site="wp", path="/draft-secret/", expect=404),
    dict(name="wp/scheduled-hidden", site="wp", path="/scheduled-secret/", expect=404),
    dict(name="wp/protected-form", site="wp", path="/members-only/", expect=200),
    dict(name="wp/protected-unlock", site="wp", method="POST", path="/wp-login.php?action=postpass",
         headers=FORM + [("Referer", "https://wp.localhost/members-only/")],
         body=form(lambda run: [("post_password", run.env["POST_PASSWORD"]), ("Submit", "Enter")]),
         expect=302),
    dict(name="wp/protected-unlocked", site="wp", path="/members-only/", expect=200),
    # REST API, anonymous
    dict(name="wp/rest-index", site="wp", path="/wp-json/", expect=200),
    dict(name="wp/rest-posts", site="wp", path="/wp-json/wp/v2/posts?per_page=2", expect=200),
    dict(name="wp/rest-post-by-slug", site="wp", path="/wp-json/wp/v2/posts?slug=hello-rig", expect=200),
    dict(name="wp/rest-categories-plain", site="wp", path="/?rest_route=/wp/v2/categories", expect=200),
    dict(name="wp/rest-drafts-anon", site="wp", path="/wp-json/wp/v2/posts?status=draft", expect=400),
    dict(name="wp/rest-options", site="wp", method="OPTIONS", path="/wp-json/wp/v2/posts", expect=200),
    dict(name="wp/rest-post-anon", site="wp", method="POST", path="/wp-json/wp/v2/posts", headers=JSON,
         body=as_json({"title": "Nope", "status": "publish"}), expect=401),
    dict(name="wp/rest-404", site="wp", path="/wp-json/wp/v2/nothing", expect=404),
    dict(name="wp/xmlrpc", site="wp", method="POST", path="/xmlrpc.php", headers=[("Content-Type", "text/xml")],
         body=b"<?xml version=\"1.0\"?><methodCall><methodName>demo.sayHello</methodName></methodCall>",
         expect=200),
    dict(name="wp/admin-ajax-anon", site="wp", method="POST", path="/wp-admin/admin-ajax.php", headers=FORM,
         body=b"action=nothing", expect=400),
    # REST API with the application password
    dict(name="wp/rest-drafts-auth", site="wp", auth="wp-app", cookies=False,
         path="/wp-json/wp/v2/posts?status=draft,future&context=edit&_fields=id,slug,status", expect=200,
         save=grab_json("wp_draft", lambda d: next(p["id"] for p in d if p["slug"] == "draft-secret"))),
    dict(name="wp/rest-draft-anon", site="wp", cookies=False, path="/wp-json/wp/v2/posts/{wp_draft}", expect=401),
    dict(name="wp/draft-by-id-anon", site="wp", cookies=False, path="/?p={wp_draft}", expect=404),
    dict(name="wp/rest-me", site="wp", auth="wp-app", cookies=False, path="/wp-json/wp/v2/users/me", expect=200),
    dict(name="wp/rest-create", site="wp", auth="wp-app", cookies=False, method="POST",
         path="/wp-json/wp/v2/posts", headers=JSON, expect=201,
         body=as_json({"title": "Made by REST", "content": "Created by the rig.", "status": "publish",
                       "date": "2024-05-01T10:00:00", "categories": [], "slug": "made-by-rest"}),
         save=grab_json("wp_new", lambda d: d["id"])),
    dict(name="wp/rest-update-put", site="wp", auth="wp-app", cookies=False, method="PUT",
         path="/wp-json/wp/v2/posts/{wp_new}", headers=JSON, expect=200,
         body=as_json({"title": "Made by REST, edited", "excerpt": "Edited with PUT."})),
    dict(name="wp/rest-created-page", site="wp", path="/made-by-rest/", expect=200),
    dict(name="wp/rest-delete", site="wp", auth="wp-app", cookies=False, method="DELETE",
         path="/wp-json/wp/v2/posts/{wp_new}?force=true", expect=200),
    dict(name="wp/rest-deleted-page", site="wp", path="/made-by-rest/", expect=404),
    dict(name="wp/rest-bad-json", site="wp", auth="wp-app", cookies=False, method="POST",
         path="/wp-json/wp/v2/posts", headers=JSON, body=b'{"title": ', expect=400),
    dict(name="wp/rest-media-upload", site="wp", auth="wp-app", cookies=False, method="POST",
         path="/wp-json/wp/v2/media", expect=201,
         headers=[("Content-Type", "image/png"), ("Content-Disposition", 'attachment; filename="rest-upload.png"')],
         body=noise_png(400, 300, seed=7),
         save=grab_json("wp_rest_media", lambda d: urllib.parse.urlsplit(d["source_url"]).path)),
    dict(name="wp/rest-media-file", site="wp", path="{wp_rest_media}", expect=200),
    # A comment, then the post as its author sees it
    dict(name="wp/comment-post", site="wp", method="POST", path="/wp-comments-post.php", headers=FORM,
         body=form([("comment_post_ID", "{wp_hello}"), ("author", "Visitor"), ("email", "visitor@example.com"),
                    ("url", ""), ("comment", "A comment posted by the rig."), ("submit", "Post Comment"),
                    ("comment_parent", "0")]),
         expect=302, save=location_path("wp_comment_loc")),
    dict(name="wp/comment-follow", site="wp", path="{wp_comment_loc}", expect=200),
    dict(name="wp/comment-empty", site="wp", method="POST", path="/wp-comments-post.php", headers=FORM,
         body=form([("comment_post_ID", "{wp_hello}"), ("author", "Visitor"), ("email", "visitor@example.com"),
                    ("comment", "")]), expect=(200, 400)),
    # Admin session
    dict(name="wp/login-form", site="wp", path="/wp-login.php", expect=200),
    dict(name="wp/login-bad", site="wp", method="POST", path="/wp-login.php", headers=FORM, expect=200,
         body=form([("log", "admin"), ("pwd", "wrong-password"), ("wp-submit", "Log In"), ("testcookie", "1")])),
    dict(name="wp/login", site="wp", method="POST", path="/wp-login.php", headers=FORM, expect=302,
         body=form(lambda run: [("log", "admin"), ("pwd", run.env["WP_ADMIN_PASSWORD"]), ("wp-submit", "Log In"),
                                ("redirect_to", "https://wp.localhost/wp-admin/"), ("testcookie", "1")])),
    dict(name="wp/admin-dashboard", site="wp", path="/wp-admin/", expect=200,
         save=grab("wp_logout", r"action=logout(?:&amp;|&#038;|&)_wpnonce=([0-9a-f]{10})")),
    dict(name="wp/admin-posts", site="wp", path="/wp-admin/edit.php", expect=200),
    dict(name="wp/admin-edit-post", site="wp", path="/wp-admin/post.php?post={wp_hello}&action=edit", expect=200),
    dict(name="wp/admin-media", site="wp", path="/wp-admin/upload.php?mode=list", expect=200),
    dict(name="wp/admin-comments", site="wp", path="/wp-admin/edit-comments.php", expect=200),
    dict(name="wp/admin-permalinks", site="wp", path="/wp-admin/options-permalink.php", expect=200),
    dict(name="wp/admin-draft-preview", site="wp", path="/?p={wp_draft}&preview=true", expect=200),
    dict(name="wp/admin-upload-form", site="wp", path="/wp-admin/media-new.php?browser-uploader", expect=200,
         save=grab("wp_media_nonce", r'name="_wpnonce" value="([0-9a-f]{10})"')),
    dict(name="wp/admin-upload-multipart", site="wp", method="POST", path="/wp-admin/media-new.php", headers=MULTI,
         body=multipart([("post_id", "0"), ("_wpnonce", "{wp_media_nonce}"),
                         ("_wp_http_referer", "/wp-admin/media-new.php?browser-uploader"),
                         ("html-upload", "Upload")],
                        [("async-upload", "multipart-upload.png", "image/png", noise_png(300, 200, seed=3))]),
         expect=302),
    dict(name="wp/admin-media-after", site="wp", path="/wp-admin/upload.php?mode=list", expect=200),
    dict(name="wp/rest-cookie-no-nonce", site="wp", path="/wp-json/wp/v2/users/me", expect=401),
    dict(name="wp/logout", site="wp", path="/wp-login.php?action=logout&_wpnonce={wp_logout}", expect=302),
    dict(name="wp/admin-after-logout", site="wp", path="/wp-admin/", expect=302),
] + static_cases("wp", "wp", CSS_WP, IMG_WP)

JO = [
    dict(name="joomla/home", site="joomla", path="/", expect=200),
    dict(name="joomla/home-head", site="joomla", method="HEAD", path="/", expect=200),
    dict(name="joomla/index-php", site="joomla", path="/index.php", expect=301),
    dict(name="joomla/blog", site="joomla", path="/news", expect=200),
    dict(name="joomla/blog-page-2", site="joomla", path="/news?start=4", expect=200),
    dict(name="joomla/article", site="joomla", path="/news/hello-rig", expect=200),
    dict(name="joomla/article-head", site="joomla", method="HEAD", path="/news/hello-rig", expect=200),
    dict(name="joomla/article-trailing-slash", site="joomla", path="/news/hello-rig/", expect=(200, 301, 404)),
    dict(name="joomla/category-list", site="joomla", path="/guides", expect=200),
    dict(name="joomla/menu-article", site="joomla", path="/about", expect=200),
    dict(name="joomla/tag", site="joomla", path="/component/tags/tag/alpha", expect=200),
    dict(name="joomla/non-sef", site="joomla", path="/index.php?option=com_content&view=article&id=1&catid=8",
         expect=(200, 301)),
    dict(name="joomla/index-path-info", site="joomla", path="/index.php/news", expect=301),
    dict(name="joomla/feed-rss", site="joomla", path="/news?format=feed&type=rss", expect=200),
    dict(name="joomla/feed-atom", site="joomla", path="/?format=feed&type=atom", expect=200),
    dict(name="joomla/search", site="joomla", path="/component/finder/search?q=rigmarole", expect=200),
    dict(name="joomla/search-none", site="joomla", path="/component/finder/search?q=nothingmatches", expect=200),
    dict(name="joomla/404-page", site="joomla", path="/no-such-page", expect=404),
    dict(name="joomla/404-media", site="joomla", path="/media/missing.css", expect=404),
    dict(name="joomla/draft-hidden", site="joomla", path="/news/draft-secret", expect=404),
    dict(name="joomla/scheduled-hidden", site="joomla", path="/news/scheduled-secret", expect=404),
    dict(name="joomla/registered-hidden", site="joomla", path="/news/registered-only", expect=(403, 303)),
    dict(name="joomla/site-login-form", site="joomla", path="/component/users/login", expect=200),
    dict(name="joomla/redirect-dir-no-slash", site="joomla", path="/administrator", expect=301, body_cmp="ignore"),
    # Web Services API (Basic authentication)
    dict(name="joomla/api-anon", site="joomla", cookies=False, path="/api/index.php/v1/content/articles",
         headers=JAPI, expect=401),
    dict(name="joomla/api-articles", site="joomla", auth="joomla", cookies=False,
         path="/api/index.php/v1/content/articles", headers=JAPI, expect=200),
    dict(name="joomla/api-articles-pretty", site="joomla", auth="joomla", cookies=False,
         path="/api/v1/content/articles?page[limit]=2", headers=JAPI, expect=200),
    dict(name="joomla/api-categories", site="joomla", auth="joomla", cookies=False,
         path="/api/index.php/v1/content/categories", headers=JAPI, expect=200,
         save=grab_json("jo_news", lambda d: next(c["id"] for c in d["data"] if c["attributes"]["alias"] == "news"))),
    dict(name="joomla/api-create", site="joomla", auth="joomla", cookies=False, method="POST",
         path="/api/index.php/v1/content/articles", headers=JAPI + JSON, expect=200,
         body=as_json(lambda run: {"title": "Made by API", "alias": "made-by-api", "catid": run.vars.get("jo_news"),
                                   "language": "*", "state": 1,
                       "articletext": "<p>Created by the rig.</p>", "created": "2024-05-01 10:00:00",
                       "publish_up": "2024-05-01 10:00:00", "metadesc": "", "metakey": ""}),
         save=grab_json("jo_new", lambda d: d["data"]["id"])),
    dict(name="joomla/api-created-page", site="joomla", path="/news/made-by-api", expect=200),
    dict(name="joomla/api-patch", site="joomla", auth="joomla", cookies=False, method="PATCH",
         path="/api/index.php/v1/content/articles/{jo_new}", headers=JAPI + JSON, expect=200,
         body=as_json({"title": "Made by API, edited"})),
    dict(name="joomla/api-trash", site="joomla", auth="joomla", cookies=False, method="PATCH",
         path="/api/index.php/v1/content/articles/{jo_new}", headers=JAPI + JSON, expect=200,
         body=as_json({"state": -2})),
    dict(name="joomla/api-delete", site="joomla", auth="joomla", cookies=False, method="DELETE",
         path="/api/index.php/v1/content/articles/{jo_new}", headers=JAPI, expect=204),
    dict(name="joomla/api-deleted", site="joomla", auth="joomla", cookies=False,
         path="/api/index.php/v1/content/articles/{jo_new}", headers=JAPI, expect=404),
    dict(name="joomla/api-media-upload", site="joomla", auth="joomla", cookies=False, method="POST",
         path="/api/index.php/v1/media/files", headers=JAPI + JSON, expect=200,
         body=as_json({"path": "local-images:/rig/api-upload.png",
                       "content": base64.b64encode(noise_png(400, 300, seed=5)).decode()})),
    dict(name="joomla/api-media-file", site="joomla", path="/images/rig/api-upload.png", expect=200),
    # Admin session
    dict(name="joomla/admin-login-form", site="joomla", path="/administrator/", expect=200,
         save=saves(grab("jo_token", r'name="([0-9a-f]{32})" value="1"'),
                    grab("jo_return", r'name="return" value="([^"]*)"'))),
    dict(name="joomla/admin-login", site="joomla", method="POST", path="/administrator/index.php", headers=FORM,
         body=form(lambda run: [("username", "admin"), ("passwd", run.env["JOOMLA_ADMIN_PASSWORD"]),
                                ("option", "com_login"), ("task", "login"),
                                ("return", run.vars.get("jo_return", "")), (run.vars.get("jo_token", "x"), "1")]),
         expect=303),
    dict(name="joomla/admin-home", site="joomla", path="/administrator/index.php", expect=200,
         save=grab("jo_admin_token", r'"csrf\.token":"([0-9a-f]{32})"')),
    dict(name="joomla/admin-articles", site="joomla", path="/administrator/index.php?option=com_content&view=articles",
         expect=200),
    dict(name="joomla/admin-categories", site="joomla",
         path="/administrator/index.php?option=com_categories&view=categories&extension=com_content", expect=200),
    dict(name="joomla/admin-menu-items", site="joomla",
         path="/administrator/index.php?option=com_menus&view=items&menutype=mainmenu", expect=200),
    dict(name="joomla/admin-media", site="joomla", path="/administrator/index.php?option=com_media", expect=200),
    dict(name="joomla/admin-media-api", site="joomla",
         path="/administrator/index.php?option=com_media&format=json&mediatypes=0,1,2,3&task=api.files"
              "&url=&temp=&path=local-images:/rig/&{jo_admin_token}=1",
         expect=200),
    dict(name="joomla/admin-logout", site="joomla",
         path="/administrator/index.php?option=com_login&task=logout&{jo_admin_token}=1", expect=303),
    dict(name="joomla/admin-after-logout", site="joomla", path="/administrator/index.php", expect=200),
] + static_cases("joomla", "jo", CSS_JO, IMG_JO)



def moved(name, site, path, expect, **more):
    return dict(name=f"{site}/moved-{name}", site=site, path=path, expect=expect, body_cmp="ignore", **more)


# The redirect lines of slot/php.conf and nginx/conf.d/.
MOVED = [
    moved("home", "www", "/", 301),
    moved("deep", "www", "/2024/03/?page=2&x=%2F%20y", 301),
    moved("encoded-path", "www", "/%61bout/caf%C3%A9/", 301),
    moved("post", "www", "/wp-login.php", 301, method="POST", headers=FORM, body=b"log=nobody"),
    moved("head", "www", "/about/", 301, method="HEAD"),
    moved("one-page", "old", "/any/where", 302),
    moved("address", "wp", "/old-post", 301),
    moved("address-query", "wp", "/old-post?utm_source=rig", 301),
    moved("folder", "wp", "/blog", 302),
    moved("folder-slash", "wp", "/blog/", 302),
    moved("folder-deep", "wp", "/blog/page/2/?x=1", 302),
    moved("script", "wp", "/old.php?id=7", 301),
    moved("form", "wp", "/old-form", 303, method="POST", headers=FORM, body=b"a=1"),
    moved("rpc", "wp", "/old-rpc", 308, method="POST", headers=[("Content-Type", "text/xml")], body=b"<x/>"),
    moved("folder", "joomla", "/old-news/hello-rig", 301),
    moved("address-query", "joomla", "/old-about?tmpl=component", 307),
    # Not the redirected ones: their neighbours go to the CMS.
    dict(name="wp/not-moved-slash", site="wp", path="/old-post/", expect=(301, 404)),
    dict(name="wp/not-moved-neighbour", site="wp", path="/blogs", expect=(301, 404)),
]

def denied(name, site, path, **more):
    return dict(name=f"{site}/denied-{name}", site=site, path=path, expect=403, body_cmp="ignore", **more)


# The allow, deny and header lines of slot/php.conf and nginx/conf.d/.
ACCESS = [
    denied("file", "wp", "/license.txt"),
    denied("encoded", "wp", "/licens%65.txt?x=1"),
    denied("script", "wp", "/wp-trackback.php"),
    denied("script-post", "wp", "/wp-trackback.php", method="POST", headers=FORM, body=b"url=x"),
    denied("folder", "wp", "/wp-admin/maint/repair.php"),
    denied("folder-missing", "wp", "/wp-admin/maint/none.php"),
    denied("folder", "joomla", "/cli/joomla.php"),
    denied("logs", "joomla", "/administrator/logs/error.php", method="HEAD"),
    denied("file", "joomla", "/htaccess.txt"),
    # Neighbours that the lines leave alone, and files with each kind of header line.
    dict(name="wp/not-denied-login", site="wp", path="/wp-login.php", expect=200),
    dict(name="wp/lines-svg", site="wp", path="/wp-admin/images/wordpress-logo.svg", expect=200),
    dict(name="wp/lines-script", site="wp", path="/wp-includes/js/jquery/jquery.min.js?ver=3.7.1", expect=200),
    dict(name="joomla/lines-svg", site="joomla", path="/media/templates/administrator/atum/images/joomla-pattern.svg", expect=200),
]

CASES = WP + JO + MOVED + ACCESS

# Requests a front can answer from the WordPress docroot alone, without PHP: static files,
# conditionals, ranges, a directory redirect, 404s. For a front that serves files only today
# (tlsweb before FastCGI); with PHP behind it, these also run as part of the full list.
STATIC = [c for c in WP if c["name"] in {
    "wp/readme-static", "wp/dot-segments", "wp/redirect-dir-no-slash", "wp/404-upload",
}] + [c for c in WP if c["name"].startswith(("wp/static-", "wp/image-")) and c["name"] != "wp/static-missing"] + [
    dict(name="wp/static-missing-css", site="wp", path="/wp-includes/css/none.css", expect=404, body_cmp="ignore"),
    dict(name="wp/static-dir-no-index", site="wp", path="/wp-content/uploads/2024/03/", expect=(403, 404),
         body_cmp="ignore"),
]

CASE_SETS = {"all": CASES, "static": STATIC}
