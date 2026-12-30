// A résumé, read on the person's own computer. The file is never sent. Its text loses the name, contact details,
// schools, places and dates here, before the rest is sent to be matched with jobs.

export const MAX_RESUME = 12_000; // characters; the server takes no more
export const MAX_WANT = 200;
const MAX_FILE = 10 * 1024 * 1024;
const MAX_BYTES = 15_000; // of the whole request, a little under the server's limit

/** What someone matches jobs with: a cleaned résumé, what they want, or both. */
export type Mine = { resume: string; want: string };

/** A problem with a file, in words for the person. */
export class FileProblem extends Error {}

const MONTH = "(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?|spring|summer|fall|winter|present|current|expected)";
const DATE = new RegExp(`\\b${MONTH}\\.?\\s*(?:\\d{1,2},?\\s*)?(?=\\d{4}|\\s*[-–—]|\\s*$|\\))|\\b(?:19|20)\\d\\d\\b|\\b\\d+(?:[.,]\\d+)?[%+x]?(?![\\w#+])`, "gi");
const PHONE = /(?:\+?\d{1,2}[\s.-]?)?\(?\b\d{3}\)?[\s.-]{1,2}\d{3}[\s.-]\d{4}\b/;
const CONTACT = new RegExp(`\\S+@\\S+|https?://\\S+|\\bwww\\.\\S+|\\S*\\b(?:linkedin|github|gitlab)\\.(?:com|io)\\S*|\\blinkedin\\b|${PHONE.source}`, "i");
const STREET = /\b\d+\s+(?:[NSEW]\.?\s+)?(?:[A-Z0-9][\w.]*\s+){1,4}(?:St|Street|Ave|Avenue|Rd|Road|Blvd|Boulevard|Dr|Drive|Ln|Lane|Ct|Court|Way|Pl|Place|Pkwy|Terrace)\b\.?(?:,?\s*(?:Apt|Unit|Suite|#)\.?\s*\w+)?/g;
const PLACE = /\b[A-Z][A-Za-z.]+(?: [A-Z][a-z]+)*, (?:A[KLRZ]|C[AOT]|D[CE]|FL|GA|HI|I[ADLN]|K[SY]|LA|M[ADEINOST]|N[CDEHJMVY]|O[HKR]|PA|RI|S[CD]|T[NX]|UT|V[AT]|W[AIVY])\b/g;
const SCHOOL = /[^,;|·•\n]*\b(?:University|College|High School|Academy|Institute of)\b[^,;|·•\n]*/g;
const ROLE = /\b(?:engineer|developer|analyst|nurse|manager|intern|designer|teacher|technician|student|assistant|specialist|accountant|scientist|consultant|associate|coordinator|representative|administrator|writer|resume|résumé|curriculum|vitae|summary|objective|experience|education|skills|projects)\b/i;

const HEADING = /^\W*(?:my\s+)?(?:resume|résumé|cv|curriculum vitae)\W*$/i;

/** The name a résumé starts with, or "" when its first line isn't one ("Maria Lopez, RN" is; "Data analyst" isn't). */
export function nameIn(line: string): string {
  const name = (line.split(/\s*[,|·•–—]\s*|\s{2,}|\s-\s/)[0] ?? "").trim();
  const words = name.split(/\s+/);
  const ok = words.length >= 2 && words.length <= 5 && words.every((w) => /^["“'(]?\p{Lu}[\p{L}.'’-]*["”')]?$/u.test(w));
  return ok && !ROLE.test(name) ? name : "";
}

/** A part of a name as it may be written elsewhere: LOPEZ, Lopez. */
const cased = (part: string) =>
  [part, part.toUpperCase(), part.toLowerCase().replace(/(?<!\p{L})\p{L}/gu, (letter) => letter.toUpperCase())];

/** A résumé without who the person is: no name, contact lines, addresses, schools, places or dates. What is left is
what they can do, line by line. */
export function clean(text: string): string {
  const lines = text.normalize("NFKC").replace(/\r\n?/g, "\n").split("\n").map((l) => l.trim());
  const top = lines.filter(Boolean).slice(0, 6);
  const first = top.find((l) => !HEADING.test(l)) ?? "";
  const name = nameIn(first);
  // With contact details right under it, it is surely a name, so each part of it goes wherever it stands by itself.
  const parts = name && top.some((l) => CONTACT.test(l)) ? name.match(/[\p{L}'’-]{3,}/gu) ?? [] : [];
  const called = parts.length ? new RegExp(`(?<![\\p{L}])(?:${parts.flatMap(cased).join("|")})(?![\\p{L}])`, "gu") : null;
  // Up there a part of it is also in the odd piece of a link that ran on to the next line.
  const handle = parts.length ? new RegExp(`\\S*(?:${parts.join("|")})\\S*`, "giu") : null;
  const out: string[] = [];
  for (const [i, line] of lines.entries()) {
    let l = name ? line.split(name).join(" ") : line;
    if (i === lines.indexOf(first) && name && l.trim().length < 24) continue; // the name, and letters after it
    if (called) l = l.replace(called, " ");
    if (handle && top.includes(line)) l = l.replace(handle, " ");
    if (CONTACT.test(l)) {
      if (l.length <= 160) continue;
      l = l.replace(new RegExp(CONTACT.source, "gi"), " "); // a file whose lines all ran together
    }
    l = l.replace(STREET, " ").replace(PLACE, " ").replace(SCHOOL, " ").replace(DATE, " ");
    l = l.replace(/^[^\p{L}\p{N}.]+/u, "").replace(/\s*[|·•▪]\s*/g, ", ").replace(/(?:\s*[,–—-]\s*){2,}/g, ", ");
    l = l.replace(/\(\s*[,–—-]*\s*\)/g, " ").replace(/\s+([,;:.)](?:\s|$))/g, "$1").replace(/,(?:\s*,)+/g, ",");
    l = l.replace(/\s+/g, " ").replace(/^[\s,–—-]+|[\s,–—-]+$/g, "");
    if (l || out.at(-1)) out.push(l);
  }
  return out.join("\n").trim();
}

/** The two texts as they are sent, cut to what the server takes. */
export function fitted({ resume, want }: Mine): Mine {
  const mine = { resume: resume.trim().slice(0, MAX_RESUME), want: want.trim().slice(0, MAX_WANT) };
  while (new TextEncoder().encode(JSON.stringify(mine)).length > MAX_BYTES) mine.resume = mine.resume.slice(0, -500);
  return mine;
}

/** The text of a PDF, Word (.docx) or plain text file. What kind it is comes from what is in it, not from its name. */
export async function readFile(file: Blob): Promise<string> {
  if (file.size > MAX_FILE) throw new FileProblem("That file is over 10 MB. Choose a smaller one, or paste the text.");
  const data = new Uint8Array(await file.arrayBuffer());
  const starts = (...bytes: number[]) => bytes.every((b, i) => data[i] === b);
  let text: string;
  try {
    if (starts(0x25, 0x50, 0x44, 0x46)) text = await (await import("./pdf.ts")).pdfText(data); // loaded only when needed
    else if (starts(0x50, 0x4b)) text = await docxText(data);
    else if (starts(0xd0, 0xcf) || starts(0x7b, 0x5c, 0x72, 0x74, 0x66)) throw new FileProblem("That is an older Word file. Save it as PDF or .docx, or paste the text.");
    else text = new TextDecoder("utf-8", { fatal: true }).decode(data);
  } catch (e) {
    if (e instanceof FileProblem) throw e;
    throw new FileProblem("That file couldn't be read. Try a PDF or .docx, or paste the text.");
  }
  if (text.replace(/\s/g, "").length < 100) throw new FileProblem("There is hardly any text in that file; it may be a picture. Paste the text instead.");
  return text;
}

const MAX_UNPACKED = 20 * 1024 * 1024; // a small file can unpack to a huge one

/** The text of a .docx: a zip file with the document as XML inside. */
export async function docxText(data: Uint8Array): Promise<string> {
  const xml = new TextDecoder().decode(await unzipped(data, "word/document.xml"));
  const said = xml
    .replace(/<w:del\b[^>]*>.*?<\/w:del>/gs, "") // struck out in tracked changes
    .replace(/<\/w:p>|<w:(?:br|cr)\b[^>]*>/g, "\n")
    .replace(/<w:tab\b[^>]*>|<\/w:tc>/g, " ")
    .replace(/<[^>]*>/g, "");
  return said.replace(/&(?:#x([0-9a-f]+)|#(\d+)|(\w+));/gi, (all, hex, dec, name) => {
    const code = hex ? parseInt(hex, 16) : dec ? Number(dec) : 0;
    if (code) return code <= 0x10ffff ? String.fromCodePoint(code) : "";
    return ({ amp: "&", lt: "<", gt: ">", quot: '"', apos: "'" } as Record<string, string>)[name] ?? all;
  });
}

/** One file out of a zip. */
async function unzipped(data: Uint8Array, wanted: string): Promise<Uint8Array> {
  const view = new DataView(data.buffer, data.byteOffset, data.byteLength);
  let end = data.length - 22; // the list of files is found from a mark at the very end
  while (end >= 0 && view.getUint32(end, true) !== 0x06054b50) end--;
  if (end < 0) throw new Error("not a zip");
  let at = view.getUint32(end + 16, true);
  for (let n = view.getUint16(end + 10, true); n > 0; n--) {
    if (view.getUint32(at, true) !== 0x02014b50) break;
    const [how, size] = [view.getUint16(at + 10, true), view.getUint32(at + 20, true)];
    const [name, extra, note] = [view.getUint16(at + 28, true), view.getUint16(at + 30, true), view.getUint16(at + 32, true)];
    if (new TextDecoder().decode(data.subarray(at + 46, at + 46 + name)) === wanted) {
      const head = view.getUint32(at + 42, true);
      const start = head + 30 + view.getUint16(head + 26, true) + view.getUint16(head + 28, true);
      const packed = data.slice(start, start + size);
      return how === 0 ? packed : inflated(packed);
    }
    at += 46 + name + extra + note;
  }
  throw new FileProblem("That isn't a Word document. Try a PDF or .docx, or paste the text.");
}

/** Unpacked data, giving up past MAX_UNPACKED. */
async function inflated(packed: Uint8Array<ArrayBuffer>): Promise<Uint8Array> {
  const reader = new Blob([packed]).stream().pipeThrough(new DecompressionStream("deflate-raw")).getReader();
  const parts: Uint8Array[] = [];
  let size = 0;
  for (let next = await reader.read(); !next.done; next = await reader.read()) {
    size += next.value.length;
    if (size > MAX_UNPACKED) throw new Error("too big");
    parts.push(next.value);
  }
  const out = new Uint8Array(size);
  let at = 0;
  for (const p of parts) {
    out.set(p, at);
    at += p.length;
  }
  return out;
}
