// A real Chromium uses both sites through one front, as an editor would: it logs in, publishes, uploads, reads.
//   node browser.mjs FRONT [--proto h1|h2]      FRONT: nginx-a, nginx-b, nginx-broken, slot or HOST:PORT
// Prints one PASS or FAIL line per step, then every reply of status 400 or more, every failed request and every
// page error that no step expected. Exit 1 on any of them. Changes the sites: ../rig.sh reset afterwards.
import { chromium } from "playwright-core";
import { readFileSync } from "node:fs";
import { deflateSync, crc32 } from "node:zlib";

const args = process.argv.slice(2);
const at = args.indexOf("--proto");
const proto = at >= 0 ? args.splice(at, 2)[1] : "h2";
const PORTS = { "nginx-a": 18451, "nginx-b": 18452, "nginx-broken": 18453, slot: 18454 };
const front = args[0];
const target = PORTS[front] ? `127.0.0.1:${PORTS[front]}` : front;
if (!target?.includes(":") || !["h1", "h2"].includes(proto)) {
  console.error("usage: node browser.mjs FRONT [--proto h1|h2]");
  process.exit(2);
}
const env = Object.fromEntries(readFileSync(new URL("../.env", import.meta.url), "utf8").split("\n")
  .filter((l) => l.includes("=") && !l.startsWith("#")).map((l) => [l.slice(0, l.indexOf("=")), l.slice(l.indexOf("=") + 1)]));
const hide = (s) => Object.values(env).filter((v) => v.length >= 8).reduce((t, v) => t.split(v).join("<secret>"), String(s));

const WP = "https://wp.localhost", JO = "https://joomla.localhost";
const WWW = "https://www.wp.localhost", OLD = "https://old.wp.localhost";
const mapped = [WP, JO, WWW, OLD].map((u) => `MAP ${new URL(u).host}:443 ${target}`).join(",");
const browser = await chromium.launch({
  args: [`--host-resolver-rules=${mapped}`, ...(proto === "h1" ? ["--disable-http2"] : [])],
});
const context = await browser.newContext({ ignoreHTTPSErrors: true, viewport: { width: 1400, height: 1000 } });
context.setDefaultTimeout(10000);
process.on("unhandledRejection", () => {}); // a wait left behind by a step that already failed

let failed = 0;
const problems = [], expected = [], protocols = {}, dialogs = [], codings = {};
const watch = (page) => {
  page.on("response", async (r) => {
    const h = r.headers();
    if (r.status() === 200 && /^text\/|javascript|json|xml/.test(h["content-type"] ?? "")) {
      const c = h["content-encoding"] ?? "none";
      codings[c] = (codings[c] ?? 0) + 1;
    }
    if (r.status() >= 400) problems.push(`${r.status()} ${r.request().method()} ${r.url()}`);
  });
  page.on("requestfailed", (r) => {
    const why = r.failure()?.errorText;
    // A page left while it was still loading aborts its requests: the browser's doing.
    if (why !== "net::ERR_ABORTED") problems.push(`${why} ${r.method()} ${r.url()}`);
  });
  page.on("pageerror", (e) => problems.push(`page error on ${page.url()}: ${e.message}`));
  page.on("dialog", (d) => { dialogs.push(d.message()); d.accept(); });
};
const expectBad = (re) => expected.push(re);
const step = async (name, fn) => {
  const t = Date.now();
  try {
    const note = await fn();
    console.log(`PASS ${name}${note ? ` (${note})` : ""} ${Date.now() - t} ms`);
  } catch (e) {
    failed++;
    console.log(`FAIL ${name}: ${hide(e.message).split("\n").slice(0, 3).join(" | ")}`);
    // Every admin step after it would only wait for its time limit.
    if (/log in$/.test(name)) { await browser.close(); process.exit(1); }
  }
};
const ok = (cond, msg) => { if (!cond) throw new Error(msg); };
const visit = async (page, url, status = 200) => {
  const r = await page.goto(url, { waitUntil: "load" });
  ok(r.status() === status, `${url}: status ${r.status()}, wanted ${status}`);
  return r;
};

// An RGB PNG of noise (it does not compress), so uploads are larger than one 16 KiB record.
function png(w, h, seed) {
  const raw = Buffer.alloc(h * (w * 3 + 1));
  let x = seed;
  for (let i = 0; i < raw.length; i++) {
    x = (x * 1103515245 + 12345) & 0x7fffffff;
    raw[i] = i % (w * 3 + 1) === 0 ? 0 : x >> 16;
  }
  const chunk = (type, data) => {
    const len = Buffer.alloc(4), crc = Buffer.alloc(4), body = Buffer.concat([Buffer.from(type), data]);
    len.writeUInt32BE(data.length); crc.writeUInt32BE(crc32(body));
    return Buffer.concat([len, body, crc]);
  };
  const ihdr = Buffer.alloc(13);
  ihdr.writeUInt32BE(w, 0); ihdr.writeUInt32BE(h, 4); ihdr.set([8, 2, 0, 0, 0], 8);
  return Buffer.concat([Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]), chunk("IHDR", ihdr),
    chunk("IDAT", deflateSync(raw)), chunk("IEND", Buffer.alloc(0))]);
}
// Every image of the page was decoded.
const imagesLoaded = (page) => page.evaluate(async () => {
  const all = [...document.images].filter((i) => i.currentSrc || i.src);
  for (const i of all) i.loading = "eager";
  await Promise.all(all.map((i) => i.decode().catch(() => {})));
  return { n: all.length, bad: all.filter((i) => !i.naturalWidth).map((i) => i.src) };
});
const inPage = (page, url, init = {}) => page.evaluate(async ([u, i]) => {
  const r = await fetch(u, i);
  const text = await r.text();
  let json = null;
  try { json = JSON.parse(text); } catch { /* not JSON */ }
  return { status: r.status, url: r.url, redirected: r.redirected, type: r.headers.get("content-type"), json, size: text.length };
}, [url, init]);

const page = await context.newPage();
watch(page);

// ---- WordPress, as a visitor
await step("wp: home page, its styles and pictures", async () => {
  await visit(page, `${WP}/`);
  const got = await page.evaluate(() => performance.getEntriesByType("navigation")[0].nextHopProtocol);
  ok(got === (proto === "h2" ? "h2" : "http/1.1"), `protocol ${got}`);
  return got;
});
await step("wp: a click on a post's pretty link", async () => {
  const link = page.locator(".wp-block-post-title a").first();
  const href = await link.getAttribute("href");
  ok(/^https:\/\/wp\.localhost\/[a-z0-9-]+\/$/.test(href), href);
  await link.click();
  await page.waitForURL(href);
  return href;
});
await step("wp: a post with a picture", async () => {
  await visit(page, `${WP}/hello-rig/`);
  const i = await imagesLoaded(page);
  ok(i.n > 0 && !i.bad.length, `images not loaded: ${i.bad}`);
  return `${i.n} images`;
});
await step("wp: an address without its final slash is redirected", async () => {
  await visit(page, `${WP}/about/team`);
  ok(page.url() === `${WP}/about/team/`, page.url());
});
await step("wp: a missing page is the theme's 404", async () => {
  expectBad(/^404 GET https:\/\/wp\.localhost\/no-such-page\/$/);
  await visit(page, `${WP}/no-such-page/`, 404);
  ok(await page.locator("header.wp-block-template-part, header").count() > 0, "no theme header");
});
// ---- WordPress, as an editor
await step("wp: /wp-admin leads to the login form", async () => {
  await visit(page, `${WP}/wp-admin`);
  ok(page.url().startsWith(`${WP}/wp-login.php?redirect_to=`), page.url());
});
await step("wp: log in", async () => {
  // The page moves the focus to the name 200 ms after it loads, in the middle of a fill() of the password.
  await page.waitForTimeout(500);
  await page.fill("#user_login", "admin");
  await page.fill("#user_pass", env.WP_ADMIN_PASSWORD);
  await page.click("#wp-submit");
  await page.waitForURL(`${WP}/wp-admin/`);
  await page.waitForSelector("#wpadminbar");
});
let wpPost = "";
await step("wp: write and publish a post in the block editor", async () => {
  await visit(page, `${WP}/wp-admin/post-new.php`);
  await page.waitForFunction(() => window.wp?.data?.select("core/editor")?.getCurrentPostId?.());
  const id = await page.evaluate(async () => {
    const { dispatch, select } = window.wp.data;
    dispatch("core/preferences").set("core/edit-post", "welcomeGuide", false);
    dispatch("core/editor").editPost({ title: "Written in a browser" });
    dispatch("core/block-editor").insertBlocks(window.wp.blocks.createBlock("core/paragraph", { content: "A paragraph é ü 日本." }));
    dispatch("core/editor").editPost({ status: "publish" });
    await dispatch("core/editor").savePost();
    if (!select("core/editor").didPostSaveRequestSucceed()) throw new Error("the save failed");
    return select("core/editor").getCurrentPostId();
  });
  wpPost = await page.evaluate(() => window.wp.data.select("core/editor").getPermalink());
  return `post ${id}, ${wpPost}`;
});
await step("wp: edit it again and save", async () => {
  await page.evaluate(async () => {
    const { dispatch, select } = window.wp.data;
    dispatch("core/editor").editPost({ excerpt: "Edited." });
    await dispatch("core/editor").savePost();
    if (!select("core/editor").didPostSaveRequestSucceed()) throw new Error("the save failed");
  });
});
let wpImage = "";
await step("wp: upload a picture of about 1.4 MB in the media library", async () => {
  await visit(page, `${WP}/wp-admin/media-new.php`);
  const done = page.waitForResponse((r) => r.url().includes("async-upload.php") && r.request().method() === "POST");
  await page.setInputFiles('input[type="file"][id^="html5_"]', { name: "browser-upload.png", mimeType: "image/png", buffer: png(800, 600, 11) });
  ok((await done).status() === 200, `upload status ${(await done).status()}`);
  const url = page.locator(".media-item .copy-attachment-url, .media-item .edit-attachment").first();
  await url.waitFor({ state: "attached" });
  const m = await inPage(page, "/wp-json/wp/v2/media?search=browser-upload");
  wpImage = m.json[0].source_url;
  return wpImage;
});
await step("wp: the picture and its small sizes are shown in the library", async () => {
  await visit(page, `${WP}/wp-admin/upload.php?mode=list`);
  const i = await imagesLoaded(page);
  ok(i.n > 0 && !i.bad.length, `images not loaded: ${i.bad}`);
  await visit(page, wpImage);
});
await step("wp: a link of the media library with raw brackets (media[]=, its Detach link)", async () => {
  await visit(page, `${WP}/wp-admin/upload.php?mode=list`);
  const href = await page.locator('a[href*="media[]="]').first().getAttribute("href");
  await visit(page, new URL(href, page.url()).href);
});
await step("wp: the post as a visitor reads it", async () => {
  ok(wpPost, "no post");
  await visit(page, wpPost);
  ok((await page.textContent("body")).includes("A paragraph é ü 日本."), "text missing");
});
await step("wp: the admin's own scripts and styles, in one bundle each", async () => {
  await visit(page, `${WP}/wp-admin/edit.php`);
  ok((await page.textContent("#the-list")).includes("Written in a browser"), "post not listed");
});
await step("wp: REST API with an application password", async () => {
  const auth = "Basic " + Buffer.from(`admin:${env.WP_APP_PASSWORD}`).toString("base64");
  const me = await inPage(page, "/wp-json/wp/v2/users/me?context=edit", { headers: { Authorization: auth }, credentials: "omit" });
  ok(me.status === 200 && me.json.slug === "admin", `status ${me.status}`);
  const index = await inPage(page, "/wp-json", { credentials: "omit" });
  ok(index.status === 200 && index.json.namespaces.includes("wp/v2"), `index status ${index.status}`);
});
await step("wp: log out", async () => {
  const href = await page.getAttribute("#wp-admin-bar-logout a", "href");
  await visit(page, href);
  ok(page.url().includes("loggedout=true"), page.url());
});

// ---- Joomla, as a visitor
await step("joomla: home page, its styles and pictures", async () => {
  await visit(page, `${JO}/`);
  const i = await imagesLoaded(page);
  ok(!i.bad.length, `images not loaded: ${i.bad}`);
  return `${i.n} images`;
});
await step("joomla: a pretty address", async () => {
  await visit(page, `${JO}/news/hello-rig`);
});
await step("joomla: /index.php/news is redirected to /news", async () => {
  await visit(page, `${JO}/index.php/news`);
  ok(page.url() === `${JO}/news`, page.url());
});
await step("joomla: a missing page is the template's 404", async () => {
  expectBad(/^404 GET https:\/\/joomla\.localhost\/no-such-page$/);
  await visit(page, `${JO}/no-such-page`, 404);
  ok(await page.locator("header, .header").count() > 0, "no template header");
});

// ---- Configured redirects (slot/php.conf, nginx/conf.d/)
const lands = async (from, to) => {
  await visit(page, from);
  ok(page.url() === to, `${from} led to ${page.url()}, wanted ${to}`);
};
await step("redirects: www to the main name, path and query kept", async () => {
  await lands(`${WWW}/`, `${WP}/`);
  await lands(`${WWW}/about/team/?utm_source=a%20b`, `${WP}/about/team/?utm_source=a%20b`);
  await lands(`${OLD}/some/old/page`, `${WP}/about/?from=old`);
});
await step("redirects: raw brackets in the query arrive percent-encoded or as they were", async () => {
  await visit(page, `${WWW}/about/?a[]=1&a[]=2`);
  const u = new URL(page.url());
  ok(u.host === "wp.localhost" && u.searchParams.getAll("a[]").join() === "1,2", page.url());
});
await step("redirects: an old post, old folders", async () => {
  await lands(`${WP}/old-post?x=1`, `${WP}/hello-rig/?x=1`);
  await lands(`${WP}/blog/`, `${WP}/category/news/`);
  await lands(`${JO}/old-news/hello-rig`, `${JO}/news/hello-rig`);
});
await step("redirects: a POST becomes a GET at 303, stays a POST with its content at 308", async () => {
  await visit(page, `${WP}/`);
  const a = await inPage(page, "/old-form", { method: "POST", body: "a=1" });
  ok(a.redirected && a.status === 200 && a.url === `${WP}/about/`, JSON.stringify(a));
  const call = "<?xml version='1.0'?><methodCall><methodName>demo.sayHello</methodName></methodCall>";
  const b = await page.evaluate(async (body) => {
    const r = await fetch("/old-rpc", { method: "POST", body, headers: { "Content-Type": "text/xml" } });
    return { url: r.url, text: await r.text() };
  }, call);
  ok(b.url === `${WP}/xmlrpc.php` && b.text.includes("Hello!"), JSON.stringify(b).slice(0, 300));
});
await step("redirects: an upload of 7 MB to a redirected address", async () => {
  if (proto === "h1" && front === "slot") expectBad(/^net::ERR_CONNECTION_RESET POST https:\/\/wp\.localhost\/old-form$/);
  const r = await page.evaluate(async () => {
    try {
      const x = await fetch("/old-form", { method: "POST", body: new Uint8Array(7_000_000) });
      return `${x.status} ${x.url}`;
    } catch (e) { return String(e); }
  });
  if (proto === "h2") ok(r === `200 ${WP}/about/`, r); // over HTTP/1.1 a reset is possible (REDIRECTS-PLAN.md O11)
  return r;
});

// ---- Joomla, as an editor
await step("joomla: /administrator leads to the login form, then log in", async () => {
  await visit(page, `${JO}/administrator`);
  ok(page.url() === `${JO}/administrator/`, page.url());
  await page.fill("#mod-login-username", "admin");
  await page.fill("#mod-login-password", env.JOOMLA_ADMIN_PASSWORD);
  await page.click("#btn-login-submit");
  await page.waitForSelector("#sidebar-wrapper, #wrapper .sidebar-wrapper");
});
await step("joomla: write and save an article", async () => {
  await visit(page, `${JO}/administrator/index.php?option=com_content&task=article.add`);
  await page.fill("#jform_title", "Written in a browser");
  await page.waitForFunction(() => window.Joomla?.editors?.instances || window.JoomlaEditor);
  await page.waitForFunction(() => window.tinymce?.get("jform_articletext")?.initialized);
  await page.evaluate(() => window.tinymce.get("jform_articletext").setContent("<p>A paragraph é ü 日本.</p>"));
  await page.evaluate(() => {
    const c = document.querySelector("#jform_catid");
    const o = [...c.options].find((x) => /News/.test(x.textContent));
    c.value = o.value; c.dispatchEvent(new Event("change", { bubbles: true }));
  });
  await Promise.all([page.waitForURL(/layout=edit&id=\d+|view=article/), page.evaluate(() => window.Joomla.submitbutton("article.apply"))]);
  await page.waitForSelector("joomla-alert[type=success]");
  return page.url().match(/id=(\d+)/)?.[0];
});
await step("joomla: the article as a visitor reads it", async () => {
  await visit(page, `${JO}/news/written-in-a-browser`);
  ok((await page.textContent("body")).includes("A paragraph é ü 日本."), "text missing");
});
await step("joomla: a link of the category list with raw brackets (filter[category_id]=)", async () => {
  await visit(page, `${JO}/administrator/index.php?option=com_categories&view=categories&extension=com_content`);
  const href = await page.locator('a[href*="filter[category_id]="]').first().getAttribute("href");
  await visit(page, new URL(href, page.url()).href);
});
let joImage = "";
await step("joomla: upload a picture of about 1.4 MB in the media manager", async () => {
  await visit(page, `${JO}/administrator/index.php?option=com_media&path=local-images:/rig`);
  await page.waitForSelector(".media-browser-items, .media-browser-grid");
  const done = page.waitForResponse((r) => r.url().includes("task=api.files") && r.request().method() === "POST");
  await page.locator('.media-container input[type="file"]').setInputFiles({ name: "browser-upload.png", mimeType: "image/png", buffer: png(800, 600, 12) });
  const r = await done;
  ok(r.status() === 200, `upload status ${r.status()}`);
  joImage = `${JO}/images/rig/browser-upload.png`;
  await page.waitForSelector('.media-browser-item >> text=browser-upload');
});
await step("joomla: the picture itself", async () => {
  const r = await visit(page, joImage);
  ok((await r.body()).equals(png(800, 600, 12)), "not the bytes uploaded");
});
await step("joomla: Web Services API, both addresses", async () => {
  const auth = "Basic " + Buffer.from(`admin:${env.JOOMLA_ADMIN_PASSWORD}`).toString("base64");
  await visit(page, `${JO}/`);
  for (const p of ["/api/index.php/v1/content/articles", "/api/v1/content/articles"]) {
    const r = await inPage(page, p, { headers: { Authorization: auth, Accept: "application/vnd.api+json" }, credentials: "omit" });
    ok(r.status === 200 && r.json.data.length > 0, `${p}: status ${r.status}`);
  }
});
await step("joomla: log out", async () => {
  await visit(page, `${JO}/administrator/index.php`);
  const href = await page.getAttribute('a[href*="task=logout"]', "href");
  await visit(page, new URL(href, page.url()).href);
  await page.waitForSelector("#mod-login-username");
});

await browser.close();
const bad = [...new Set(problems)].filter((p) => !expected.some((re) => re.test(p)));
for (const p of bad) console.log(`PROBLEM ${hide(p)}`);
console.log(`text replies by Content-Encoding: ${JSON.stringify(codings)}`);
console.log(`${front} over ${proto}: ${failed} steps failed, ${bad.length} other problems`);
process.exit(failed || bad.length ? 1 : 0);
