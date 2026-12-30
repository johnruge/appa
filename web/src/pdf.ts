// The text of a PDF, read by Mozilla's pdf.js in this browser. A part of the page of its own: only someone who
// is about to choose a file downloads it.
import { getDocument, GlobalWorkerOptions, PDFWorker } from "pdfjs-dist/legacy/build/pdf.mjs";
import worker from "pdfjs-dist/legacy/build/pdf.worker.min.mjs?url";

GlobalWorkerOptions.workerSrc = worker;
const reader = new PDFWorker(); // starts loading at once, so that it is there when a file is chosen
const MAX_PAGES = 10;
const WIDE = 12; // points: a gap this wide, and wider than the letters are high, parts two things on a line, like an employer and its town

/** Every line of text, top to bottom. */
export async function pdfText(data: Uint8Array): Promise<string> {
  const task = getDocument({ data, worker: reader, useSystemFonts: false, disableFontFace: true, verbosity: 0 });
  try {
    const pdf = await task.promise;
    const lines: string[] = [];
    for (let n = 1; n <= Math.min(pdf.numPages, MAX_PAGES); n++) {
      const { items } = await (await pdf.getPage(n)).getTextContent();
      let line = "";
      let y: number | null = null;
      let high = 0;
      for (const item of items) {
        if (!("str" in item)) continue;
        const here = item.transform[5] as number;
        if (y !== null && item.str.trim() && Math.abs(here - y) > 2 && line.trim()) {
          lines.push(line);
          line = "";
        }
        line += !item.str.trim() && item.width > Math.max(WIDE, high) ? "\t" : item.str;
        if (item.str.trim()) [y, high] = [here, item.height];
        if (item.hasEOL) {
          lines.push(line);
          line = "";
          y = null;
        }
      }
      lines.push(line, "");
    }
    return lines.join("\n");
  } finally {
    await task.destroy();
  }
}
