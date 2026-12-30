import { deflateRawSync } from "node:zlib";
import { describe, expect, it } from "vitest";
import { clean, docxText, FileProblem, fitted, MAX_RESUME, nameIn, readFile } from "./resume.ts";

const RESUME = `Maria Quillfeather, RN
mquill@example.com | (555) 555-0148 | linkedin.com/in/mquill-example
482 Larkspur Ave Apt 3, Harlow Falls, OH 44999

EDUCATION
Bachelor of Science in Nursing, Tallis State University, May 2026
Skills: telemetry • IV starts • Epic
EXPERIENCE
Nurse Extern, Mercy Hospital, Dayton, OH (Jun 2025 - Present)
• Cut call-light response from 4 min to 90 sec across a 32-bed unit
• Wrote C++ and .NET tools, reviewed 100-2000 charts a week
Page 2 Maria Quillfeather`;

describe("clean", () => {
  const got = clean(RESUME);

  it("takes out who the person is", () => {
    for (const gone of ["Maria", "Quillfeather", "@", "555", "linkedin", "Larkspur", "Harlow", "44999", "Tallis", "Dayton", "2026", "Jun"]) {
      expect(got, gone).not.toContain(gone);
    }
  });

  it("keeps what they can do", () => {
    for (const kept of ["Bachelor of Science in Nursing", "telemetry, IV starts, Epic", "Nurse Extern, Mercy Hospital", "call-light response", "C++ and .NET tools", "charts a week"]) {
      expect(got, kept).toContain(kept);
    }
  });

  it("cleans the same text twice without losing more", () => {
    expect(clean(got)).toBe(got);
  });

  it("takes out parts of the name further down, nicknames, and a name under a heading", () => {
    const got = clean('RESUME\nMARIA "MIA" LOPEZ-REED\nmia@example.com\nPapers\nM. Lopez-Reed, K. Ito. Cache eviction\nMia ran the Lopezian lab');
    expect(got).not.toMatch(/maria|\bmia\b|lopez-reed/i);
    expect(got).toContain("Cache eviction");
    expect(got).toContain("Lopezian lab");
  });

  it("takes out the end of a link that ran on to the next line", () => {
    expect(clean("Ana Quill\nana@example.com | github.com/a\nquill-dev\nSQL")).toBe("SQL");
  });

  it("tidies what is left where a date or number went", () => {
    expect(clean("Ana Quill\nB.S. Nursing, May 2026, GPA 3.8, honors\nTutor (Sep 2024 - Present)\nUsed .NET, C++")).toBe("B.S. Nursing, GPA, honors\nTutor\nUsed .NET, C++");
  });

  it("leaves the words of a first line alone when nothing says it is a name", () => {
    expect(clean("Machine Learning\nWrote Machine code, Learning Go")).toBe("Wrote Machine code, Learning Go");
  });

  it("keeps a first line that isn't a name", () => {
    expect(clean("Data analyst who likes maps\nSQL")).toBe("Data analyst who likes maps\nSQL");
    expect(clean("Software Engineer\nPython")).toBe("Software Engineer\nPython");
  });

  it("strips contact details out of a file whose lines ran together, keeping the rest", () => {
    const one = clean(`JOHN DOE jd@example.com 555-555-0100 ${"Built Kafka pipelines in Scala. ".repeat(8)}`);
    expect(one).toContain("Kafka pipelines");
    expect(one).not.toMatch(/example\.com|0100/);
  });

  it("handles nothing", () => {
    expect(clean("")).toBe("");
    expect(clean("\n \n")).toBe("");
  });
});

describe("nameIn", () => {
  it.each([["Maria Lopez, RN", "Maria Lopez"], ["JOSÉ O'NEIL-PARK", "JOSÉ O'NEIL-PARK"], ["Anh T. Nguyen | Boston", "Anh T. Nguyen"], ['Ezekiel "Zeke" Tamayo', 'Ezekiel "Zeke" Tamayo'],
    ["Software Engineer", ""], ["Maria", ""], ["CURRICULUM VITAE", ""], ["I want to build things", ""]])("%s", (line, name) => {
    expect(nameIn(line)).toBe(name);
  });
});

describe("fitted", () => {
  it("never sends more than the server takes, also in scripts that need more bytes", () => {
    for (const letter of ["a", "é", "\n", "語"]) {
      const mine = fitted({ resume: `x${letter.repeat(20_000)}x`, want: "w".repeat(500) });
      expect(mine.resume.length).toBeLessThanOrEqual(MAX_RESUME);
      expect(new TextEncoder().encode(JSON.stringify(mine)).length).toBeLessThan(16 * 1024);
      expect(mine.want).toHaveLength(200);
    }
  });
});

/** A zip with one deflated file in it, the way Word writes them. */
function zip(name: string, content: string): Uint8Array<ArrayBuffer> {
  const packed = deflateRawSync(content);
  const label = Buffer.from(name);
  const local = Buffer.alloc(30);
  local.writeUInt32LE(0x04034b50, 0);
  local.writeUInt16LE(8, 8);
  local.writeUInt16LE(label.length, 26);
  const list = Buffer.alloc(46);
  list.writeUInt32LE(0x02014b50, 0);
  list.writeUInt16LE(8, 10);
  list.writeUInt32LE(packed.length, 20);
  list.writeUInt16LE(label.length, 28);
  const end = Buffer.alloc(22);
  end.writeUInt32LE(0x06054b50, 0);
  end.writeUInt16LE(1, 10);
  end.writeUInt32LE(local.length + label.length + packed.length, 16);
  return new Uint8Array(Buffer.concat([local, label, packed, list, label, end]));
}

describe("files", () => {
  const body = "<w:p><w:r><w:t>Maria Lopez</w:t></w:r></w:p><w:p><w:r><w:t xml:space=\"preserve\">R&amp;D </w:t></w:r><w:r><w:t>intern &#8211; caf&#xE9;</w:t></w:r><w:tab/><w:r><w:t>2026</w:t></w:r></w:p><w:p><w:del w:id=\"1\"><w:r><w:delText>gone</w:delText></w:r></w:del></w:p>";

  it("reads a Word file", async () => {
    expect((await docxText(zip("word/document.xml", `<w:document><w:body>${body}</w:body></w:document>`))).trim()).toBe("Maria Lopez\nR&D intern – café 2026");
  });

  it("reads plain text, and says what is wrong with the rest", async () => {
    const long = "Built things with care. ".repeat(10);
    await expect(readFile(new Blob([long]))).resolves.toBe(long);
    await expect(readFile(new Blob([zip("word/document.xml", `<w:p><w:t>${long}</w:t></w:p>`)]))).resolves.toContain("Built things");
    for (const [data, says] of [
      [new Uint8Array([0xd0, 0xcf, 0x11, 0xe0]), "older Word file"], [new Uint8Array([0xff, 0xfe, 0x00, 0x41]), "couldn't be read"],
      [zip("ppt/slides.xml", "x"), "isn't a Word document"], [new Uint8Array([0x50, 0x4b, 3, 4]), "couldn't be read"],
      ["too short", "hardly any text"], [new Uint8Array(11 * 1024 * 1024), "over 10 MB"],
    ] as [BlobPart, string][]) {
      const read = readFile(new Blob([data]));
      await expect(read).rejects.toThrow(FileProblem);
      await expect(read).rejects.toThrow(says);
    }
  });

  it("gives up on a file that unpacks to something huge", async () => {
    await expect(readFile(new Blob([zip("word/document.xml", "a".repeat(21 * 1024 * 1024))]))).rejects.toThrow("couldn't be read");
  });
});
