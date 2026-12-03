// Render docs/erd.png from docs/erd.html: headless Chrome (the macOS app) over CDP, screenshot of #d.
// Run from backend/: node scripts/render_erd.mjs ../docs/erd.html ../docs/erd.png [scale, default 1]
// (Node 22+ for the built-in WebSocket; the frontend-env node works.) Scale 2 is too big for this
// diagram: Chrome leaves parts unpainted past ~16k pixels.
import { spawn } from "node:child_process";
import { writeFileSync, mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
const [html, png] = process.argv.slice(2, 4).map((p) => resolve(p));
const SCALE = Number(process.argv[4] || 1);
const chrome = spawn("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", [
  "--headless=new", "--remote-debugging-port=9333", "--no-first-run", "--disable-gpu",
  `--user-data-dir=${mkdtempSync(join(tmpdir(), "erd-"))}`, "about:blank"], { stdio: "ignore" });
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let target;
for (let i = 0; i < 50 && !target; i++) {
  try { target = (await (await fetch("http://127.0.0.1:9333/json")).json()).find((t) => t.type === "page"); } catch {}
  if (!target) await sleep(200);
}
const ws = new WebSocket(target.webSocketDebuggerUrl);
await new Promise((r) => (ws.onopen = r));
let id = 0; const pending = new Map();
ws.onmessage = (m) => { const d = JSON.parse(m.data); if (pending.has(d.id)) { pending.get(d.id)(d); pending.delete(d.id); } };
const send = (method, params = {}) => new Promise((r) => { const n = ++id; pending.set(n, r); ws.send(JSON.stringify({ id: n, method, params })); });
const evalJs = async (e) => (await send("Runtime.evaluate", { expression: e, returnByValue: true })).result?.result?.value;
await send("Page.enable");
await send("Emulation.setDeviceMetricsOverride", { width: 1600, height: 1200, deviceScaleFactor: SCALE, mobile: false });
await send("Page.navigate", { url: "file://" + html });
for (let i = 0; i < 150 && !(await evalJs("!!document.querySelector('#d svg')")); i++) await sleep(200);
await sleep(800);
const box = await evalJs("(() => { const r = document.querySelector('#d').getBoundingClientRect(); return {x: r.x, y: r.y, width: r.width, height: r.height}; })()");
if (!box) { console.error("diagram did not render"); chrome.kill(); process.exit(1); }
// Make the viewport as big as the diagram so all of it is painted, then measure again.
await send("Emulation.setDeviceMetricsOverride", { width: Math.ceil(box.x + box.width + 24), height: Math.ceil(box.y + box.height + 24), deviceScaleFactor: SCALE, mobile: false });
await sleep(1500);
const shot = await send("Page.captureScreenshot", { format: "png", captureBeyondViewport: true, clip: { ...box, scale: SCALE } });
writeFileSync(png, Buffer.from(shot.result.data, "base64"));
console.log(`${Math.round(box.width)}x${Math.round(box.height)} css px -> ${png}`);
ws.close(); chrome.kill();
