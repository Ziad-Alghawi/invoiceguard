// Shared helpers for the demo video recorder. A scene is captured as a stream of frames from the
// browser's screencast (about 60 per second while something moves), with a camera track (zoom and
// pan) that ffmpeg applies afterwards. Nothing here touches app code.
import { mkdir, writeFile } from "node:fs/promises";
import { createRequire } from "node:module";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { COLORS } from "./colors.mjs";
import { icon } from "./icons.mjs";
import { overlay } from "./overlay.mjs";

const require = createRequire(new URL("../../apps/web/package.json", import.meta.url));
export const { chromium } = require("@playwright/test");

export const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "..");
export const BASE = process.env.VIDEO_BASE_URL ?? "https://invoiceguard.ziadalghawi.com";
export const BUILD = path.join(ROOT, "videos", "build");
// Laid out at 1600x900 (as wide as the invoice view needs) and captured as lossless PNG frames at 2x (3200x1800); zooms crop from that and are only ever scaled down to 1080p.
export const VIEWPORT = { width: 1600, height: 900 };
const PIXEL_RATIO = 2;

export const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));
const smooth = (u) => u * u * (3 - 2 * u);

/** The one-click demo login on the landing and login pages (ADR-042); no password is involved. */
export const demoButton = (page, role) =>
  page.getByRole("button", { name: { reviewer: "Demo öffnen", approver: "Als Freigeber" }[role], exact: true });

export async function login(page, role) {
  await page.goto(`${BASE}/login`);
  await demoButton(page, role).click();
  await page.getByRole("heading", { name: "Ihre Rechnungen" }).waitFor();
}

/** Saves a logged-in session so scenes start signed in without recording the login. */
export async function saveSession(browser, role, file) {
  const context = await browser.newContext({ viewport: VIEWPORT, locale: "de-DE" });
  const page = await context.newPage();
  await login(page, role);
  await context.storageState({ path: file });
  await context.close();
}

/** Scene time in seconds. Stretches where the page was loading are cut out and do not count. */
class Clock {
  constructor() {
    this.t0 = Date.now() / 1000;
    this.gaps = [];
    this.open = null;
  }

  pause() {
    this.open ??= Date.now() / 1000;
  }

  resume() {
    if (this.open === null) return;
    this.gaps.push([this.open, Date.now() / 1000]);
    this.open = null;
  }

  now() {
    const raw = this.open ?? Date.now() / 1000;
    return raw - this.t0 - this.gaps.reduce((sum, [a, b]) => sum + (b - a), 0);
  }

  /** Scene time of a browser timestamp, or null when it falls into a cut stretch. */
  at(stamp) {
    if (this.open !== null && stamp >= this.open) return null;
    let cut = 0;
    for (const [a, b] of this.gaps) {
      if (stamp >= a && stamp < b) return null;
      if (stamp >= b) cut += b - a;
    }
    return stamp - this.t0 - cut;
  }
}

/** Collects the screencast frames of one page. */
class Capture {
  constructor(page, dir, clock) {
    this.page = page;
    this.dir = dir;
    this.clock = clock;
    this.frames = [];
    this.writes = [];
    this.held = null;
  }

  async start() {
    await mkdir(this.dir, { recursive: true });
    this.cdp = await this.page.context().newCDPSession(this.page);
    this.cdp.on("Page.screencastFrame", (event) => {
      this.cdp.send("Page.screencastFrameAck", { sessionId: event.sessionId }).catch(() => {});
      const t = this.clock.at(event.metadata.timestamp);
      if (t === null) {
        this.held = event.data;
        return;
      }
      this.add(event.data, Math.max(0, t));
    });
    await this.cdp.send("Page.startScreencast", {
      format: "png",
      maxWidth: VIEWPORT.width * PIXEL_RATIO,
      maxHeight: VIEWPORT.height * PIXEL_RATIO,
      everyNthFrame: 1,
    });
  }

  add(data, t) {
    const last = this.frames.at(-1);
    const file = path.join(this.dir, `${String(this.frames.length).padStart(6, "0")}.png`);
    this.writes.push(writeFile(file, Buffer.from(data, "base64")));
    this.frames.push({ file, t: last && t <= last.t ? last.t + 0.001 : t });
  }

  /** After a cut stretch the page may be still, so the newest frame seen during the cut is used. */
  releaseHeld() {
    if (!this.held) return;
    this.add(this.held, this.clock.now());
    this.held = null;
  }

  async stop(duration) {
    await this.cdp.send("Page.stopScreencast").catch(() => {});
    await Promise.all(this.writes);
    const folder = path.basename(this.dir);
    const list = this.frames.map((frame, i) => {
      const next = this.frames[i + 1]?.t ?? Math.max(duration, frame.t + 0.05);
      return `file '${folder}/${path.basename(frame.file)}'\nduration ${Math.max(0.001, next - frame.t).toFixed(4)}`;
    });
    const last = `${folder}/${path.basename(this.frames.at(-1).file)}`;
    await writeFile(`${this.dir}.txt`, `${list.join("\n")}\nfile '${last}'\n`);
    return this.frames.length;
  }
}

/** The scene's handle on the page: slow, visible, human-paced actions, plus camera and effects. */
export class Actor {
  constructor(page, clock, capture, speech) {
    this.page = page;
    this.clock = clock;
    this.capture = capture;
    this.speech = speech;
    this.camera = [{ t: 0, z: 1, cx: 0.5, cy: 0.5 }];
  }

  now() {
    return this.clock.now();
  }

  /** Waits until scene time t. Longer waits keep the cursor gently moving so the screen is never still. */
  async at(t) {
    for (;;) {
      const left = t - this.now();
      if (left <= 0.02) return;
      if (left > 0.9) await this.drift(Math.min(left - 0.2, 0.9) * 1000);
      else await sleep(Math.min(left * 1000, 80));
    }
  }

  async pause(ms) {
    await this.at(this.now() + ms / 1000);
  }

  async drift(ms) {
    const p = await this.page.evaluate(() => window.__fx.pos);
    const angle = Math.random() * Math.PI * 2;
    await this.page.evaluate(([x, y, d]) => window.__fx.glide(x, y, d), [
      clamp(p.x + Math.cos(angle) * 22, 30, VIEWPORT.width - 30),
      clamp(p.y + Math.sin(angle) * 14, 30, VIEWPORT.height - 30),
      ms,
    ]);
    await sleep(0);
  }

  /** Waits for sentence i of the voice-over to start. */
  async cue(i, early = 0.1) {
    await this.at(this.speech.lead + (this.speech.sentences[i]?.start ?? 0) - early);
  }

  /** Waits for a spoken word (first match from `from`), so an effect lands on it. */
  async word(text, { early = 0.12, from = 0 } = {}) {
    const wanted = text.toLowerCase();
    const hit = this.speech.words.find(
      (w, i) => i >= from && w.text.toLowerCase().replace(/[^\p{L}\p{N}]/gu, "") === wanted,
    );
    if (!hit) throw new Error(`the voice-over has no word "${text}"`);
    await this.at(this.speech.lead + hit.start - early);
  }

  // ---- camera ------------------------------------------------------------------------------

  cameraAt(t) {
    const keys = this.camera;
    const out = { ...keys[0] };
    for (let i = 1; i < keys.length; i++) {
      const u = clamp((t - keys[i - 1].t) / (keys[i].t - keys[i - 1].t), 0, 1);
      for (const k of ["z", "cx", "cy"]) out[k] += (keys[i][k] - keys[i - 1][k]) * smooth(u);
    }
    return out;
  }

  cameraGo(target, ms) {
    const start = Math.max(this.now(), this.camera.at(-1).t);
    const here = this.cameraAt(start);
    this.camera.push({ t: start + 0.001, z: here.z, cx: here.cx, cy: here.cy });
    this.camera.push({ t: start + 0.001 + ms / 1000, ...target });
  }

  /** The camera window that shows a point with the point a little above the middle. */
  framing(x, y, z) {
    const half = 0.5 / z;
    return {
      z,
      cx: clamp(x / VIEWPORT.width, half, 1 - half),
      cy: clamp(y / VIEWPORT.height + half * 0.16, half, 1 - half),
    };
  }

  /**
   * Eases the camera in on an element (about 1.5x in 0.8 s). The window is widened when it would
   * cut a heading in half, so titles are never cropped mid-word.
   */
  async zoom(locator, { z = 1.5, ms = 800 } = {}) {
    const box = await this.box(locator);
    const fit = Math.max(1.15, Math.min(z, (VIEWPORT.width * 0.9) / box.width));
    const x = box.x + box.width / 2;
    const y = box.y + box.height / 2;
    let target = this.framing(x, y, fit);
    const view = {
      x0: (target.cx - 0.5 / target.z) * VIEWPORT.width,
      x1: (target.cx + 0.5 / target.z) * VIEWPORT.width,
      y0: (target.cy - 0.5 / target.z) * VIEWPORT.height,
      y1: (target.cy + 0.5 / target.z) * VIEWPORT.height,
    };
    const cut = await this.page.evaluate(({ x0, x1, y0, y1 }) => {
      let l = Infinity;
      let r = -Infinity;
      for (const el of document.querySelectorAll("h1,h2,h3,[role=heading]")) {
        const b = el.getBoundingClientRect();
        if (!b.width || b.bottom < y0 || b.top > y1) continue;
        if ((b.left < x0 && b.right > x0) || (b.left < x1 && b.right > x1)) {
          l = Math.min(l, b.left);
          r = Math.max(r, b.right);
        }
      }
      return l < r ? { l, r } : null;
    }, view);
    if (cut) {
      const left = Math.min(view.x0, cut.l - 16);
      const right = Math.max(view.x1, cut.r + 16);
      const wider = Math.min(fit, VIEWPORT.width / (right - left));
      target = wider < 1.12 ? { z: 1, cx: 0.5, cy: 0.5 } : this.framing((left + right) / 2, y, wider);
    }
    this.cameraGo(target, ms);
  }

  zoomOut(ms = 800) {
    this.cameraGo({ z: 1, cx: 0.5, cy: 0.5 }, ms);
  }

  /** While zoomed in, the camera glides along when the cursor goes to the next area. */
  follow(x, y, ms) {
    const now = this.cameraAt(this.now());
    if (now.z <= 1.02) return;
    const half = 0.5 / now.z;
    const inside = Math.abs(x / VIEWPORT.width - now.cx) < half * 0.55 && Math.abs(y / VIEWPORT.height - now.cy) < half * 0.55;
    if (!inside) this.cameraGo(this.framing(x, y, now.z), Math.max(ms, 600));
  }

  // ---- cursor ------------------------------------------------------------------------------

  async moveTo(x, y, ms) {
    const from = await this.page.evaluate(() => window.__fx.pos);
    const dist = Math.hypot(x - from.x, y - from.y);
    const duration = ms ?? clamp(520 + dist * 0.5, 600, 900);
    this.follow(x, y, duration);
    const glide = this.page.evaluate(([a, b, d]) => window.__fx.glide(a, b, d), [x, y, duration]);
    const t0 = Date.now();
    for (;;) {
      const t = Math.min(1, (Date.now() - t0) / duration);
      const k = t < 0.5 ? 4 * t * t * t : 1 - (-2 * t + 2) ** 3 / 2;
      await this.page.mouse.move(from.x + (x - from.x) * k, from.y + (y - from.y) * k);
      if (t >= 1) break;
      await sleep(35);
    }
    await glide;
  }

  /** The box of an element's text, or of one piece of it, so a circle or zoom can hug just those words. */
  async textBox(locator, text = null) {
    const box = await locator.first().evaluate((el, wanted) => {
      if (wanted === null) {
        const range = document.createRange();
        range.selectNodeContents(el);
        const r = range.getBoundingClientRect();
        return { x: r.x, y: r.y, width: r.width, height: r.height };
      }
      const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
      for (let node = walker.nextNode(); node; node = walker.nextNode()) {
        const at = node.textContent.indexOf(wanted);
        if (at < 0) continue;
        const range = document.createRange();
        range.setStart(node, at);
        range.setEnd(node, at + wanted.length);
        const r = range.getBoundingClientRect();
        return { x: r.x, y: r.y, width: r.width, height: r.height };
      }
      return null;
    }, text);
    if (!box) throw new Error(`text "${text}" not found`);
    return box;
  }

  async box(locator) {
    if (typeof locator.waitFor !== "function") return locator;
    const target = locator.first();
    await target.waitFor({ state: "visible", timeout: 20_000 });
    let box = await target.boundingBox();
    if (box && (box.y < 60 || box.y + box.height > VIEWPORT.height - 30)) {
      const dy = await target.evaluate((el) => el.getBoundingClientRect().top - window.innerHeight * 0.3);
      await this.scroll(dy, 900);
      box = await target.boundingBox();
    }
    return box;
  }

  async scroll(dy, ms = 1100, target = "window") {
    await this.page.evaluate(([t, d, m]) => window.__fx.scroll(t, d, m), [target, dy, ms]);
    await sleep(200);
  }

  /** Moves the cursor onto an element and rests there. */
  async point(locator, hold = 500) {
    const box = await this.box(locator);
    await this.moveTo(box.x + Math.min(box.width * 0.5, 90), box.y + box.height / 2);
    await this.pause(hold);
  }

  /**
   * Cuts out a stretch (a page loading) so the video never shows it: frames are dropped, the clock
   * stands still, and the first frame afterwards is the finished page.
   */
  async hidden(action) {
    this.clock.pause();
    try {
      await action();
    } finally {
      await this.page.evaluate(() => window.__fx.nudge()).catch(() => {});
      await sleep(250);
      this.clock.resume();
      this.capture.releaseHeld();
    }
  }

  /** Clicks with a short pause before and a ripple. With `nav`, the page load after it is cut out. */
  async click(locator, { nav = false, settle = 500 } = {}) {
    const box = await this.box(locator);
    const x = box.x + Math.min(box.width / 2, 80);
    const y = box.y + box.height / 2;
    await this.moveTo(x, y);
    await sleep(240);
    await this.page.evaluate(([a, b]) => window.__fx.ripple(a, b), [x, y]);
    await this.page.mouse.down();
    await sleep(70);
    await this.page.mouse.up();
    if (!nav) return sleep(settle);
    await this.hidden(async () => {
      if (nav !== true) await nav.first().waitFor({ state: "visible", timeout: 20_000 });
      await this.page.waitForLoadState("load");
      await sleep(700);
    });
  }

  async type(locator, text, perChar = 50) {
    await this.click(locator, { settle: 200 });
    await this.page.keyboard.type(text, { delay: perChar });
    await sleep(300);
  }

  // ---- effects -----------------------------------------------------------------------------

  /** A loop that draws itself around an element. */
  async circle(locator, options = {}) {
    const box = await this.box(locator);
    await this.page.evaluate(([r, o]) => window.__fx.circle(r, o), [box, options]);
  }

  /** A highlighter stroke behind some words. */
  async highlight(locator, options = {}) {
    const box = await this.box(locator);
    await this.page.evaluate(([r, o]) => window.__fx.highlight(r, o), [box, options]);
  }

  /** Same as `circle`; kept so older scenes read the same. */
  async mark(locator, ms = 2200) {
    await this.circle(locator, { hold: ms - 650 });
  }

  /** An arrow that draws itself towards an element, coming from the given side. */
  async arrow(locator, { side = "left", color, hold } = {}) {
    const box = await this.box(locator);
    const cx = box.x + box.width / 2;
    const cy = box.y + box.height / 2;
    const reach = { left: [-170, -90], right: [170, -90], top: [-60, -140], bottom: [60, 140] }[side];
    const to = {
      x: side === "left" ? box.x - 10 : side === "right" ? box.x + box.width + 10 : cx,
      y: side === "top" ? box.y - 10 : side === "bottom" ? box.y + box.height + 10 : cy,
    };
    const from = { x: to.x + reach[0], y: to.y + reach[1] };
    await this.page.evaluate(([a, b, o]) => window.__fx.arrow(a, b, o), [from, to, { color, hold }]);
  }

  /** Dims the rest of the screen around an element. */
  async spot(locator, options = {}) {
    const box = await this.box(locator);
    await this.page.evaluate(([r, o]) => window.__fx.spot(r, o), [box, options]);
  }

  /** A flat icon that pops in above an element (an element or a box from `textBox`). */
  async icon(name, locator, { dx = 0, dy = 0, hold = 1500 } = {}) {
    const box = await this.box(locator);
    const spec = {
      ...icon(name),
      x: clamp(box.x + box.width / 2 + dx, 90, VIEWPORT.width - 90),
      y: Math.max(90, box.y - 80 + dy),
      hold,
    };
    await this.page.evaluate((s) => window.__fx.icon(s), spec);
  }
}

/**
 * Records one scene in its own browser context. `speech` holds the voice-over timings; the act
 * receives the Actor; `before` gets the page ready ahead of the first frame. Returns the length in seconds and the camera track for ffmpeg.
 */
export async function recordScene(browser, { id, session, startUrl, before, act, speech }) {
  const context = await browser.newContext({
    viewport: VIEWPORT,
    deviceScaleFactor: PIXEL_RATIO,
    locale: "de-DE",
    colorScheme: "light",
    storageState: session ?? undefined,
  });
  await context.addInitScript(overlay);
  await context.addCookies([{ name: "THEME", value: "light", url: BASE }]);
  const page = await context.newPage();
  if (startUrl) {
    await page.goto(startUrl.startsWith("http") ? startUrl : BASE + startUrl);
    await page.waitForLoadState("load");
    await before?.(page);
    await sleep(1100);
  } else {
    await page.setContent(`<!doctype html><body style="margin:0;background:${COLORS.paper}">`);
  }
  const clock = new Clock();
  const capture = new Capture(page, path.join(BUILD, "raw", id), clock);
  await capture.start();
  await page.evaluate(() => window.__fx?.nudge());
  const actor = new Actor(page, clock, capture, { lead: 0.35, words: [], sentences: [], ...speech });
  try {
    await act(actor, page);
  } finally {
    const duration = clock.now();
    const frames = await capture.stop(duration);
    await context.close();
    await writeFile(
      path.join(BUILD, "raw", `${id}.json`),
      JSON.stringify({ duration, frames, camera: actor.camera }),
    );
  }
  return { duration: clock.now(), frames: capture.frames.length, camera: actor.camera };
}
