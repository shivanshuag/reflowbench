import { readFile } from "node:fs/promises";
import { join } from "node:path";
import { pathToFileURL } from "node:url";

const root = process.argv[2];
const input = process.argv[3];
const { getDocument } = await import(pathToFileURL(join(root, "legacy/build/pdf.mjs")));
const directory = (name) => join(root, name) + "/";
const loading = getDocument({
  data: new Uint8Array(await readFile(input)),
  cMapUrl: directory("cmaps"),
  standardFontDataUrl: directory("standard_fonts"),
  wasmUrl: directory("wasm"),
  useWorkerFetch: false,
  isEvalSupported: false,
  verbosity: 0,
});
const pdf = await loading.promise;
try {
  const pages = [];
  for (let i = 1; i <= pdf.numPages; i += 1) {
    const page = await pdf.getPage(i);
    const text = await page.getTextContent();
    pages.push(text.items.map((item) => item.str + (item.hasEOL ? "\n" : "")).join(""));
    page.cleanup();
  }
  process.stdout.write(pages.join("\f"));
} finally {
  await loading.destroy();
}
