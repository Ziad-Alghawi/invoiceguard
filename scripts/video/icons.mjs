// Flat icons for the key words in the voice-over. The shapes come from Lucide (ISC licence), which is
// already installed with the web app (lucide-react); nothing new is downloaded.
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import path from "node:path";

const require = createRequire(new URL("../../apps/web/package.json", import.meta.url));
const packageRoot = path.resolve(path.dirname(require.resolve("lucide-react")), "..", "..");

function shapes(name) {
  const source = readFileSync(path.join(packageRoot, "dist", "esm", "icons", `${name}.mjs`), "utf-8");
  const match = source.match(/node: (\[[\s\S]*?\n  \])/);
  if (!match) throw new Error(`lucide icon ${name} has an unexpected format`);
  const nodes = new Function(`return ${match[1]}`)();
  return nodes
    .map(([tag, attrs]) => {
      const list = Object.entries(attrs)
        .filter(([key]) => key !== "key")
        .map(([key, value]) => `${key}="${value}"`);
      return `<${tag} ${list.join(" ")}/>`;
    })
    .join("");
}

const RED = "#ef4444";
const AMBER = "#f59e0b";
const GREEN = "#22c55e";
const BLUE = "#3b82f6";
const VIOLET = "#a78bfa";

const DEFINITIONS = {
  fraud: { lucide: "venetian-mask", accent: RED, cross: true },
  blocked: { lucide: "lock", accent: AMBER },
  skonto: { lucide: "coins", accent: AMBER, label: "-2 %" },
  mail: { lucide: "mail", accent: BLUE, fly: true },
  approved: { lucide: "circle-check", accent: GREEN },
  ai: { lucide: "sparkles", accent: VIOLET },
  tax: { lucide: "section", accent: BLUE },
};

/** The icon with its markup and style, ready to hand to the page's `__fx.icon`. */
export function icon(name) {
  const { lucide, ...style } = DEFINITIONS[name] ?? (() => {
    throw new Error(`no icon called ${name}`);
  })();
  return { svg: shapes(lucide), ...style };
}
