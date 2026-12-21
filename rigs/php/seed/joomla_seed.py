#!/usr/bin/env python3
"""Seeds Joomla through its Web Services API on nginx-a: categories, tags, articles, an image, menu items."""
import base64
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import riglib  # noqa: E402
from pngmake import gradient_png  # noqa: E402

ENV = riglib.load_env()
ADDR = riglib.front_addr("nginx-a")
AUTH = riglib.basic("admin", ENV["JOOMLA_ADMIN_PASSWORD"])


def api(method, path, data=None):
    headers = [("Authorization", AUTH), ("Accept", "application/vnd.api+json")]
    body = None
    if data is not None:
        headers.append(("Content-Type", "application/json"))
        body = json.dumps(data).encode()
    r = riglib.request(ADDR, "joomla.localhost", method, "/api/index.php/v1/" + path, headers, body)
    if r.status not in (200, 201, 204):
        sys.exit(f"joomla seed: {method} {path} gave {r.status}: {r.text()[:600]}")
    return json.loads(r.body) if r.body else None


def new_id(doc):
    return int(doc["data"]["id"])


def main():
    cats = {}
    for title, alias in (("News", "news"), ("Guides", "guides")):
        cats[alias] = new_id(api("POST", "content/categories", {
            "title": title, "alias": alias, "published": 1, "language": "*", "access": 1,
            "parent_id": 1, "description": f"<p>{title} category.</p>"}))
    tags = {}
    for title, alias in (("Alpha", "alpha"), ("Beta", "beta")):
        tags[alias] = new_id(api("POST", "tags", {
            "title": title, "alias": alias, "published": 1, "language": "*", "access": 1, "parent_id": 1,
            "description": ""}))

    png = gradient_png()
    api("POST", "media/files", {"path": "local-images:/rig", "name": "rig"})
    api("POST", "media/files", {"path": "local-images:/rig/sample.png",
                                "content": base64.b64encode(png).decode()})

    def article(title, alias, cat, date, state=1, tag=(), featured=0, access=1, publish_up=None, image=False):
        data = {"title": title, "alias": alias, "catid": cats[cat], "language": "*", "state": state,
                "access": access, "featured": featured, "created": date, "publish_up": publish_up or date,
                "articletext": f"<p>{title}: sample text for the rig. Searchable word: rigmarole.</p>",
                "tags": [tags[t] for t in tag], "metadesc": "", "metakey": ""}
        if image:
            data["images"] = {"image_intro": "images/rig/sample.png", "image_intro_alt": "Rig sample",
                              "image_fulltext": "images/rig/sample.png", "image_fulltext_alt": "Rig sample"}
        return new_id(api("POST", "content/articles", data))

    article("Hello Rig", "hello-rig", "news", "2024-03-01 10:00:00", tag=("alpha",), featured=1, image=True)
    article("Second News", "second-news", "news", "2024-03-05 09:30:00", tag=("alpha", "beta"), featured=1)
    article("Third News", "third-news", "news", "2024-03-09 08:15:00", tag=("beta",))
    article("A Guide", "a-guide", "guides", "2024-04-02 12:00:00", tag=("beta",))
    about = article("About", "about", "guides", "2024-01-15 10:00:00")
    article("Registered Only", "registered-only", "news", "2024-04-10 11:00:00", access=2)
    article("Draft Secret", "draft-secret", "news", "2024-04-11 11:00:00", state=0)
    article("Scheduled Secret", "scheduled-secret", "news", "2024-04-12 11:00:00", publish_up="2099-01-01 00:00:00")

    # com_content's extension id, from the Home item the installer made.
    items = api("GET", "menus/site/items?filter[menutype]=mainmenu")["data"]
    com_content = next(int(i["attributes"]["component_id"]) for i in items if i["attributes"]["home"] in (1, "1"))

    def menu(title, alias, link, request, ordering):
        api("POST", "menus/site/items", {
            "menutype": "mainmenu", "title": title, "alias": alias, "type": "component",
            "link": link, "request": request, "component_id": com_content, "published": 1, "language": "*", "access": 1,
            "parent_id": 1, "browserNav": 0, "home": 0, "menuordering": ordering, "params": {}})
    menu("News", "news", f"index.php?option=com_content&view=category&layout=blog&id={cats['news']}",
         {"id": cats["news"]}, -1)
    menu("Guides", "guides", f"index.php?option=com_content&view=category&id={cats['guides']}",
         {"id": cats["guides"]}, -1)
    menu("About", "about", f"index.php?option=com_content&view=article&id={about}", {"id": about}, -1)
    print("joomla seeded")


main()
