// Print your own GA7 questions as text, offline.
//   curl -s https://exam.sanand.workers.dev/exam-tds-2026-09-ga7.js -o ga7.js
//   npm i lit-html@3
//   node questions.mjs you@ds.study.iitm.ac.in > questions.txt
import { readFileSync, writeFileSync } from "node:fs";
const src = readFileSync("ga7.js", "utf8")
  .replaceAll("https://cdn.jsdelivr.net/npm/lit-html@3/lit-html.js", "lit-html")
  .replace("or();let r=[", "let r=[")                 // skip the page's DevTools blocker
  .replace("return ke(r,s),Object", "return Object"); // skip rendering into the page
writeFileSync("ga7.local.mjs", src);
const { questions } = await import("./ga7.local.mjs");
const flat = (v) => v == null || v === false ? "" : Array.isArray(v) ? v.map(flat).join("") :
  typeof v === "object" && v.strings ? v.strings.map((s, i) => s + (i < v.values.length ? flat(v.values[i]) : "")).join("") :
  typeof v === "function" ? "" : String(v);
for (const [id, q] of Object.entries(await questions({ email: process.argv[2] }, {}))) {
  console.log("=====", id);
  console.log(flat(q.question).replace(/<[^>]+>/g, " ").replace(/[ \t]+/g, " ").replace(/\n\s*\n+/g, "\n"));
}
