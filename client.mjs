// Node.js 20+ server-side only. Do not embed the secret in a public web page.
import { readFile } from "node:fs/promises";
import { basename } from "node:path";
const [file, task = "ocr"] = process.argv.slice(2);
const key = process.env.OCR_API_KEY;
const base = (process.env.OCR_BASE_URL || "http://127.0.0.1:7867").replace(/\/+$/, "");
if (!key || !file) throw new Error("设置 OCR_API_KEY 后运行 node client.mjs 图片路径 [ocr|table|ticket]");
const form = new FormData();
form.set("task", task);
form.set("max_tokens", task === "table" ? "8192" : "4096");
form.set("file", new Blob([await readFile(file)]), basename(file));
const res = await fetch(base + "/v1/ocr", {
  method: "POST", headers: { "X-API-Key": key }, body: form,
  signal: AbortSignal.timeout(300000), redirect: "error",
});
if (!res.ok) throw new Error("HTTP " + res.status + "  " + await res.text());
console.log(JSON.stringify(await res.json(), null, 2));
