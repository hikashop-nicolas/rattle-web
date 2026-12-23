// Chromium starts at http://www.example.com/ and must end on tlsweb's page.   node browser.mjs PORT80 TLSWEB   (HOST:PORT each; see rig.py)
import { createRequire } from "node:module";
const { chromium } = createRequire(new URL("../php/browser/package.json", import.meta.url))("playwright-core");
const [plain, tls] = process.argv.slice(2);
const N = "www.example.com";
const browser = await chromium.launch({ args: [`--host-resolver-rules=MAP ${N}:80 ${plain},MAP ${N}:443 ${tls}`, "--disable-features=HttpsUpgrades,HttpsFirstBalancedModeAutoEnable"] });
const page = await (await browser.newContext({ ignoreHTTPSErrors: true })).newPage();
let failed = 0;
const check = (name, ok, info) => { console.log(ok ? "PASS" : "FAIL", name, ok ? "" : JSON.stringify(info)); if (!ok) failed = 1; };
const seen = [];
page.on("response", (r) => seen.push(`${r.status()} ${r.url()}`));
const r = await page.goto(`http://${N}/page.html?a=1#part`);
check("the first reply is port80's 308", seen[0] === `308 http://${N}/page.html?a=1`, seen);
check("the page arrives over https", r.status() === 200 && (await page.title()) === "over TLS", seen);
check("the address is kept, with its query and fragment", (await page.textContent("#q")) === `https://${N}/page.html?a=1#part`, page.url());
const [post] = await Promise.all([page.waitForRequest((q) => q.method() === "POST" && q.url().startsWith("https:")),
  page.goto("about:blank").then(() => page.setContent(`<form method=post action="http://${N}/page.html"><input name=k value=v></form><script>document.forms[0].submit()</script>`))]);
check("a form sent to http:// arrives as a POST with its content", post.postData() === "k=v", post.postData());
await browser.close();
process.exit(failed);
