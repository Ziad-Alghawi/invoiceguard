// Prints the width of words in the subtitle font (regular and bold, at 100 px) so the subtitle box
// fits the text: node measure.mjs < words.json  (a JSON array of strings, output a JSON object).
import { readFileSync } from "node:fs";

import { chromium } from "./lib.mjs";

const words = JSON.parse(readFileSync(0, "utf-8"));
const browser = await chromium.launch();
const page = await browser.newPage();
const widths = await page.evaluate((list) => {
  const g = document.createElement("canvas").getContext("2d");
  const measure = (weight, text) => {
    g.font = `${weight} 100px "Segoe UI", Inter, Arial, sans-serif`;
    return g.measureText(text).width;
  };
  return Object.fromEntries(list.map((w) => [w, { regular: measure(400, w), bold: measure(700, w) }]));
}, words);
await browser.close();
process.stdout.write(JSON.stringify(widths));
