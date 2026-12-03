// Records every scene as its own clip: node record.mjs [pitch|tour|all] [--only id,id]
// Needs the audio first (tts.py): each scene's cues come from its sentence timings.
import { mkdir, readFile, rm } from "node:fs/promises";
import path from "node:path";

import { BUILD, chromium, demoLogins, recordScene, saveSession } from "./lib.mjs";
import { hiddenPage } from "./prep.mjs";
import { CLEANUP, PREP, SCENES } from "./scenes.mjs";

const here = path.dirname(new URL(import.meta.url).pathname.replace(/^\/(\w:)/, "$1"));
const narration = JSON.parse(await readFile(path.join(here, "narration.json"), "utf-8"));

const args = process.argv.slice(2);
const which = args.find((a) => !a.startsWith("--")) ?? "all";
const onlyIdx = args.indexOf("--only");
const only = onlyIdx >= 0 ? new Set(args[onlyIdx + 1].split(",")) : null;

const ids = [];
for (const [name, scenes] of Object.entries(narration.videos)) {
  if (which !== "all" && which !== name) continue;
  ids.push("title", ...scenes.map((s) => s.id));
}
const todo = [...new Set(ids)].filter((id) => !only || only.has(id));

async function speechFor(id) {
  if (SCENES[id].silent) return {};
  return JSON.parse(await readFile(path.join(BUILD, "audio", `${id}.json`), "utf-8"));
}

await mkdir(path.join(BUILD, "raw"), { recursive: true });
const browser = await chromium.launch();
const logins = await demoLogins(browser);
const sessions = {};
for (const role of ["approver", "reviewer"]) {
  sessions[role] = path.join(BUILD, `${role}.json`);
  await saveSession(browser, logins[role], sessions[role]);
}

const prepared = new Set();
const failed = [];
for (const id of todo) {
  const scene = SCENES[id];
  console.log(`\n== ${id}`);
  try {
    for (const need of scene.needs ?? []) {
      if (prepared.has(need)) continue;
      console.log(`   preparing ${need}`);
      const hidden = await hiddenPage(browser, logins.approver);
      try {
        await PREP[need](hidden.page);
      } finally {
        await hidden.close();
      }
      prepared.add(need);
    }
    await rm(path.join(BUILD, "raw", id), { recursive: true, force: true });
    const timeout = new Promise((_, reject) => setTimeout(() => reject(new Error("scene took longer than 4 minutes")), 240_000));
    const result = await Promise.race([recordScene(browser, {
      id,
      session: scene.session ? sessions[scene.session] : null,
      startUrl: scene.url,
      speech: await speechFor(id),
      ctx: { logins },
      act: scene.act,
    }), timeout]).finally(async () => {
      if (!scene.cleanup) return;
      const hidden = await hiddenPage(browser, logins.approver);
      try {
        await CLEANUP[scene.cleanup](hidden.page);
      } finally {
        await hidden.close();
      }
    });
    if (scene.relogin) {
      // The scene signed out, which ends the saved sessions on the server.
      for (const role of ["approver", "reviewer"]) await saveSession(browser, logins[role], sessions[role]);
    }
    console.log(`   ok: ${result.duration.toFixed(1)} s, ${result.frames} frames (${(result.frames / result.duration).toFixed(0)} per second)`);
  } catch (error) {
    const where = error.stack.split("\n").filter((l) => l.includes("scenes.mjs") || l.includes("prep.mjs"));
    console.error(`   FAILED: ${error.message.split("\n")[0]} | ${where.slice(0, 2).join(" | ")}`);
    failed.push(id);
  }
}
await browser.close();
if (failed.length) {
  console.error(`\nFailed scenes: ${failed.join(", ")}  (redo: make video SCENES=${failed.join(",")})`);
  process.exit(1);
}
