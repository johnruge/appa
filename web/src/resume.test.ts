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
    expect(clean("Ana Quill\nB.S. Nursing, May 2026, GPA 3.8, honors\nTutor (Sep 2024 - Present)\nUsed .NET, C++")).toBe("B.S. Nursing, GPA 3.8, honors\nTutor\nUsed .NET, C++");
  });

  it("leaves a first line alone when nothing says it is a name", () => {
    expect(clean("Machine Learning\nWrote Machine code, Learning Go")).toBe("Machine Learning\nWrote Machine code, Learning Go");
  });

  it.each([
    "Maria de la Cruz\nmcruz@example.com", "Ludwig van Dyke\nluddy1@example.com", "Omar al-Rashid\n(555) 555-0148", "Lopez, Maria\nx1@example.com",
    "maria lopez\nmaria.lopez@example.com", "Maria Lopez (she/her)\nml@example.com", "MARIA\nLOPEZ\nmlopez9@example.com", "李伟\nliwei@example.com",
    "Maria Lopez Software Engineer\nx1@example.com", "Maria Lopez Registered Nurse\nmlopezrn@example.com", "José Núñez\njnunez@example.com",
    "CONTACT\n(555) 555-0148\nruthcalloway@example.com\nSKILLS\nSolidWorks\nMachine Design\nRUTH CALLOWAY\nMechanical Engineer",
    "Skills\nSolidWorks\nEmma Stone-Park\nMechanical Engineer\nLINKS\nlinkedin.com/in/emma-stone-park-88a1",
    "Mechanical Engineer\nhello@tessabright.com\nTessa Bright", "RESUME\nDana Kim\nDana Kim ran the lab\nGitHub: dkim99",
    "Maria Lopez\nmql7@cornell.edu\nCornell University, Ithaca, NY\nMaria Lopez, K. Ito. Cache eviction", "Maria Lopez\tAkron, OH\nsunny22@example.com\nA\nB\nC\nD\nE\nF\nPat Quinn\npat.quinn@example.com",
    "Kim Le\nkle@example.com", "Dana Kim    Mechanical Engineer\nx1@example.com",
  ])("finds the name in %j", (top) => {
    const got = clean(`${top}\nEXPERIENCE\nRan the SQL reports with Python`);
    expect(got).not.toMatch(/maria|cruz|ludwig|dyke|omar|rashid|lopez|李|ruth|calloway|emma|stone|tessa|bright|dana|kim|jos|nunez|núñez|she|@|555/i);
    expect(got).toContain("Ran the SQL reports with Python");
    for (const kept of ["Software Engineer", "Registered Nurse", "Mechanical Engineer", "SolidWorks", "Machine Design"]) {
      if (top.includes(kept)) expect(got).toContain(kept);
    }
  });

  it.each([ // a short name is inside many words, and some names are work or tools
    ["Ava Johnson\nava@example.com", "Skills: Java, JavaScript, SQL"], ["Ana Lopez\nana@example.com", "Data Analyst\nanalytics, analysis, managing"],
    ["Ian Chen\nichen@example.com", "Kitchen technician"], ["Lin Wu\nlinwu@example.com", "Linux, online, clinical"],
    ["Taylor Cook\ntcook@example.com", "Line Cook"], ["Ruby Grant\nrgrant@example.com", "Ruby on Rails, Grant writing"], ["Jan van Dyk\njvandyk@example.com", "Drove a van"],
    ["Ava Johnson\nava.johnson@example.com\nSUMMARY", "Backend developer: Java/Spring, JavaScript/TypeScript"], ["Tim Park\ntpark@example.com", "Real-time/embedded C"], ["Ray Dalton\nrdalton@example.com", "X-ray technologist"],
    ["Tess Bright\ntbright@nursing.tallis.edu", "Bachelor of Science in Nursing"], ["Sam Medina\nsmedina@example.com", "Social Media"],
  ])("under %j keeps %j", (top, kept) => {
    expect(clean(`${top}\n${kept}`)).toMatch(new RegExp(`(?:^|\n)${kept.replace(/[+/.]/g, "\\$&")}$`));
  });

  it.each([
    ["Social media: Instagram, LinkedIn, Canva, Hootsuite"], ["Skills: ICU, OR, ER, telemetry"], ["Imaging: MRI, CT, X-ray"], ["QuickBooks, AR, AP"],
    ["Certified Medical Assistant, MA"], ["Java, Hibernate, Spring"], ["Measured leakage current"], ["Contributed to MIT-licensed tools"], ["ASP.NET, Socket.io, Amazon.com"],
    ["Triage in the fall clinic"], ["Taught College Algebra"], ["Node.js, C++, .NET, 3D"],
    ["Languages: ASP.NET/C#, VB.NET/WinForms, Socket.io/Redis"], ["CVS Health, Home Depot"],
  ])("keeps %j whole", (line) => {
    expect(clean(`Maria Quill\nmquill@example.com\nSKILLS\n${line}`)).toBe(`SKILLS\n${line}`);
  });

  it.each([
    ["Chess Engine | Rust, WebAssembly | github.com/nv/chess", "Chess Engine, Rust, WebAssembly"], ["B.S. Computer Science - University of Texas at Austin", "B.S. Computer Science"],
    ["Built a campus app at Tallis State University in React and Flask", "Built a campus app at in React and Flask"], ["UNIVERSITY OF CHICAGO, B.A. Economics", "B.A. Economics"],
    ["UC Berkeley - B.S. Data Science", "B.S. Data Science"], ["MIT, Course 6-3", "Course 6-3"], ["Club president, 2025-26", "Club president"], ["Coach (2024- ), 2021–2023", "Coach"], ["Cut calls from 4,000 to 1,900, 32% fewer", "Cut calls from 4,000 to 1,900, 32% fewer"], ["Call +44 7700 900123 or 555-0163", "Call or"], ["Penn State | Georgia Tech", ""], ["Research Assistant, Stanford", "Research Assistant"],
    ["Teaching Assistant Tallis State University", "Teaching Assistant"], ["Nurse Extern Dayton, OH", "Nurse Extern"], ["Harlow Falls, OH 44999, USA", ""], ["Akron, Ohio", ""],
    ["Lakeshore University of Harlow Valley, School of Information", "School of Information"], ["Flint Hills College of Aviation, Akron, OH", ""], ["Kish Bend Technical College", ""],
    ["University of Akron - Civil Engineering, B.S.", "Civil Engineering, B.S."], ["University of Akron Computer Science", "Computer Science"], ["University of Wisconsin - Madison", ""],
    ["Mercy General Hospital\tDayton, OH", "Mercy General Hospital"], ["Barista    Akron, OH", "Barista"], ["Welder / Fabricator\tDayton, OH", "Welder / Fabricator"],
    ["GitHub: jsmith99", ""], ["Twitter @jsmith99", "Twitter"], ["Portfolio: jsdev.io", ""], ["Date of birth: 03/12/2001", ""],
    ["Cook, 03/2024 - Present", "Cook"], ["Tutor, May 2024 – Aug 2025", "Tutor"], ["Clerk, June to August 2025", "Clerk"], ["Extern (Spring '25)", "Extern"], ["Expected graduation: Spring 2027", "Expected graduation:"],
  ])("turns %j into %j", (line, left) => {
    expect(clean(`Maria Quill\nmquill@example.com\nSKILLS\nSQL\nA\nB\nC\nD\n${line}`)).toBe(`SKILLS\nSQL\nA\nB\nC\nD${left && `\n${left}`}`);
  });

  it("takes the contact line at the top out whole, with its labels", () => {
    expect(clean("Maria Quill\nEmail: mq@example.com | LinkedIn | GitHub | mariaquill.dev | Akron, OH\nSQL")).toBe("SQL");
  });

  it("keeps a headline when the text is cleaned again", () => {
    const once = clean("Omar Haddad\nMachine Operator\nomar@example.com\nMachine Operator, Orbit Mfg\nJava, Hibernate, Spring");
    expect(once).toBe("Machine Operator\nMachine Operator, Orbit Mfg\nJava, Hibernate, Spring");
    expect(clean(once)).toBe(once);
  });

  it.each([ // names with a gap, a label, a second surname, or in the address of a page of their own
    ["Name:\tMaria Lopez\nEmail:\tmlopez@example.com\nBuilt pipelines in Kafka", /maria|lopez/i, "Built pipelines in Kafka"],
    ["Full name: Maria Lopez\nmlopez@example.com\nBuilt pipelines in Kafka", /maria|lopez/i, "Built pipelines in Kafka"],
    ["Luis Romero Garcia\nluisromero@example.com\nSQL\nGarcia, L. (2024). A paper about maps", /luis|romero|garcia/i, "A paper about maps"],
    ["Priya Venkat Raman\npvenkat@example.com\nSQL and Raman spectra", /priya|venkat|raman/i, "SQL and"],
    ["Megan Lattimore\nmlattimore@example.com\nDesigner\nmeganlattimore.netlify.app\nFigma", /megan|lattimore|netlify/i, "Designer\nFigma"],
    ["Megan Lattimore\nmlattimore@example.com\nDesigner\nin/megan-lattimore\nFigma", /megan|lattimore/i, "Designer\nFigma"],
    ["Sam Okoro\nsokoro@example.com\nSQL\nReferences\nDana Whitfield\tErin Castellano\ndwhitfield@example.org\tecastellano@example.org", /okoro|dana|whitfield|erin|castellano/i, "SQL"],
  ])("takes out the whole name of %j", (text, gone, kept) => {
    expect(clean(text)).not.toMatch(gone);
    expect(clean(text)).toContain(kept);
  });

  it.each([
    ["University of California, Berkeley", ""], ["University of California, Los Angeles", ""], ["University of Wisconsin–Madison", ""],
    ["University of Tennessee, Knoxville", ""], ["Cal State Fullerton, B.A. Business Administration", "B.A. Business Administration"],
    ["California State University, Long Beach", ""], ["Lincoln Financial, claims intern", "Lincoln Financial, claims intern"],
  ])("takes out a school with its campus: %s", (line, left) => {
    expect(clean(`Sam Okoro\nsokoro@example.com\nSkills: SQL\n${line}`)).toBe(`Skills: SQL${left && `\n${left}`}`);
  });

  it("is quick on a file with a picture or one endless line in it", () => {
    const start = performance.now();
    clean(`data:image/png;base64,${"iVBORw0KGgo".repeat(100_000)}\nSQL`);
    clean("Built Things ".repeat(100_000));
    clean("a@".repeat(90) + " " + "University ".repeat(20_000));
    clean(`University of Akron ${"-".repeat(20_000)} May 2026\n${"University of Akron - ".repeat(2000)}`);
    clean(`x${" ".repeat(59_000)}x`);
    clean("Aaaa ".repeat(20_000) + "\naaaaaaaaaaaaaaaaaaaaaaaaab@example.com");
    expect(performance.now() - start).toBeLessThan(2000);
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

describe("a header that hides who it is", () => {
  const BODY = "\nExperience\nBuilt pipelines in Python 3.11 with the full team\nCourses 100/200, Django";
  it.each([
    ["Jonathan (Jon) Smith\n312-555-0199 | jsmith22@gmail.com"],
    ["Resume of Maria Lopez\njds99@gmail.com"],
    ["maria lopez\njds99@gmail.com | 555-201-3344"],
    ["Maria Lopez\n312–555–0199\nm@example.com"],
    ["Maria Lopez\n312/555/0199\nm@example.com"],
    ["Maria Lopez\n123-45-6789\nm@example.com"],
    ["Maria Lopez\n1201 W Fulton Market Apt 1203\nm@example.com"],
    ["Maria Lopez\n742 Evergreen Terr.\nm@example.com"],
    ["Maria Lopez\n12 Elm Circle\nm@example.com"],
    ["DANA KIM\n123 MAIN ST, AUSTIN, TX 78701\n(555) 555-0148 | dkim@example.com"],
    ["Dana Kim\n1201 Broadway, Apt 4B, New York, NY 10024\n(555) 555 - 0148 | dkim@example.com"],
    ["Dana Kim\n312•555•0199 | q77@example.com"],
    ["Resume - Maria Lopez\nq77@example.com"],
    ["MARIA\nLOPEZ\nq77@example.com"],
    ["Maria\nLopez\nSan Jose, CA | (555) 555-0148"],
    ["MARIA\nDE LA CRUZ\nq77@example.com"],
    ["Maria Lopez\n1201 Broadway Apt B12\nNew York, NY 10024\nq77@example.com"],
    ["Maria Lopez\n88 Oak Ave, Unit PH2, Denver, CO 80202\nq77@example.com"],
    ["Maria Lopez\n12 St. Mary's Rd, Tulsa, OK 74103\nq77@example.com"],
    ["Maria Lopez\n77 ELM CIRCLE, UNIT 4, CHICAGO, IL 60614-2011\nq77@example.com"],
  ])("%j", (header) => expect(clean(header + BODY)).toBe(BODY.trim()));
  it("finds the name below the kind of work", () => {
    expect(clean(`Data Analyst\nMaria Lopez\nq77@example.com${BODY}`)).toBe(`Data Analyst${BODY}`);
  });
  it.each(["Maria Lopez, Dental Assistant", "Maria Lopez | Dental Assistant", "Dental Assistant\nMaria Lopez, RN", "Dental Assistant\nMaria Lopez | Akron, OH"])(
    "takes the name from beside or below the kind of work: %j", (header) => {
      const got = clean(`${header}\n(555) 555-0148 | sunny22@example.com\nWORK HISTORY\nTook x-rays\nMaria Lopez | Page 2 of 2`);
      expect(got).not.toMatch(/Maria|Lopez|Akron/);
      for (const kept of ["Dental Assistant", "WORK HISTORY", "Took x-rays"]) expect(got).toContain(kept);
    });
  it.each(["88 Willow Circle\nTulsa, OK 74103", "1201 Broadway Apt 4B", "2015 N Halsted St Apt 4", "123 MAIN ST\nTULSA, OK 74103"])(
    "finds an address in a list of contact details further down: %j", (address) => {
      const got = clean(`Maria Lopez\nRegistered Nurse\nSUMMARY\nCaring nurse.\nSKILLS\nEpic\nIV starts\nTelemetry\nCONTACT\nq77@example.com\n${address}`);
      expect(got.endsWith("Telemetry\nCONTACT")).toBe(true);
    });
  it.each(["Typing 70 WPM, Excel, Google Drive, QuickBooks", "Crew Member, 5 Guys, Union Square", "Legal Assistant, 4 Judges, District Court", "Cisco CCNA 200-301"])(
    "doesn't take a list for an address or a phone number: %j", (line) => {
      expect(clean(`Maria Lopez\nmlopez@example.com\nSKILLS\n${line}${line.startsWith("Cisco") ? " • 2024" : ""}\nEXPERIENCE\nTook orders`)).toContain(line);
    });
  it.each([
    "Jun 2022 – Aug 2023\tCashier\tCircle K", "2020 - 2022 Health Unit Coordinator, Mercy Hospital", "2021 – 2023\tFlight Attendant\tUnited Airlines",
    "May 2021 – Aug 2023\tLine Cook\tUnion Square Hospitality", "2023\tVolunteer\tUnited Way", "2021 – 2022\tDelivery Driver\tDr. Pepper", "Java 17 Spring Boot Unit Testing Mockito",
  ])("keeps the job on a line that starts with a number: %j", (line) => {
    const got = clean(`Maria Lopez\nmlopez@example.com\nEXPERIENCE\n${line}`);
    const words = line.replace(/^.*?(?=[A-Z][a-z]+ ?\t?(?:[A-Z][a-z]+ )?)/, "").split(/[\s,]+/).filter((w) => /^[A-Z][a-z]{3,}/.test(w));
    for (const word of words) expect(got).toContain(word);
  });
  it.each([
    ["Data Analyst\n(555) 555-0148 | sunny22@example.com\nPower BI, Tableau, SQL\nEXPERIENCE\nBuilt Power BI dashboards", "Built Power BI dashboards"],
    ["SKILLS\nPatient Care\nVital Signs\nCONTACT\nsunny22@example.com\nEXPERIENCE\nPatient Care Technician", "Patient Care Technician"],
    ["Junior Data Analyst\nMaria Lopez\nq77@example.com\nSKILLS\nData cleaning, Data modeling", "Data cleaning, Data modeling"],
  ])("doesn't take a skill for the name: %j", (text, kept) => {
    expect(clean(text)).toContain(kept);
    expect(clean(text)).not.toContain("Lopez");
  });
  it("keeps work that looks like a name", () => {
    expect(clean(`Python (Django) Developer\nq77@example.com${BODY}`)).toContain("Python (Django) Developer");
    expect(clean(`full stack\nq77@example.com${BODY}`)).toContain("full stack");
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

  it("doesn't cut an emoji in half", () => {
    for (const mine of [fitted({ resume: `${"a".repeat(MAX_RESUME - 1)}😀b`, want: `${"w".repeat(199)}😀` }), fitted({ resume: "😀".repeat(9000), want: "" })]) {
      expect(new TextDecoder().decode(new TextEncoder().encode(mine.resume + mine.want))).toBe(mine.resume + mine.want);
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
    expect((await docxText(zip("word/document.xml", `<w:document><w:body>${body}</w:body></w:document>`))).trim()).toBe("Maria Lopez\nR&D intern – café\t2026");
  });

  it("leaves out what Word writes besides the text", async () => {
    const xml = '<w:p><w:r><mc:AlternateContent><mc:Choice><wp:anchor><wp:posOffset>-6350</wp:posOffset><wp14:pctWidth>40</wp14:pctWidth><w:t>Side</w:t></wp:anchor></mc:Choice><mc:Fallback><w:t>Side</w:t></mc:Fallback></mc:AlternateContent></w:r><w:r><w:t> note</w:t></w:r></w:p>' +
      '<w:p><w:pPr><w:rPr><w:del w:id="1" w:author="x"/></w:rPr></w:pPr><w:r><w:t>Keep me</w:t></w:r><w:del w:id="2"><w:r><w:delText>gone</w:delText></w:r></w:del><w:r><w:instrText xml:space="preserve"> HYPERLINK </w:instrText></w:r></w:p>';
    expect((await docxText(zip("word/document.xml", xml))).trim()).toBe("Side note\nKeep me");
    const start = performance.now();
    await docxText(zip("word/document.xml", "<w:del>".repeat(100_000) + "<".repeat(100_000)));
    expect(performance.now() - start).toBeLessThan(1000);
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
