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

const MONTH = "(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)";
const DATE = new RegExp([
  `\\b(?:to\\s+)?(?:expected\\s+)?(?:${MONTH}|spring|summer|fall|autumn|winter)\\b\\.?,?\\s*(?:\\d{1,2}(?:st|nd|rd|th)?,?\\s*)?(?:(?:19|20)\\d\\d\\b|['’]\\d\\d\\b)`, // June 3, 2025
  `\\b${MONTH}\\b\\.?(?=\\s*(?:[-–—]|to\\b)\\s*(?:${MONTH}|present|current|now|\\d)\\b)`, // June - August 2025
  "(?:(?<=[-–—]\\s*)|\\bto\\s+)(?:present|current|now)\\b",
  `\\b\\d{1,2}/(?:\\d{1,2}/)?(?:\\d{4}|\\d\\d)\\b`,
  "\\b(?:19|20)\\d\\d\\b(?:[-–—]\\d\\d\\b|[-–—](?!\\d))?(?!,\\d{3})", // 2025, 2025-26
].join("|"), "gi");

const SITE = "(?:com|io|dev|me|net|org|app|ai|co|edu|tech|design|xyz|site|page|link)";
const GAP = "[\\s./\\-‐-―•·]"; // between the parts of a number: any dash will do
const PHONE = `(?:\\+?\\b\\d{1,2}${GAP}{0,2})?(?:\\(\\d{3}\\)|\\b(?!\\d{3}-\\d{3}${GAP}{2,3}(?:19|20)\\d\\d\\b)\\d{3})${GAP}{0,3}\\d{3}${GAP}{0,3}\\d{4}\\b|\\b\\d{3}[\\-‐-―]\\d{4}\\b|\\+\\d[\\d\\s().\\-‐-―]{7,17}\\d`;
const PIECES = [ // what a contact detail looks like
  "\\S+@\\S+", "https?://\\S+", "\\bwww\\.\\S+", PHONE, "\\b\\d{3}-\\d\\d-\\d{4}\\b", // the last is a Social Security number
  "\\S*\\b(?:linkedin|github|gitlab|bitbucket|behance|dribbble|kaggle|leetcode|twitter|instagram|facebook)\\.(?:com|io|net|org)\\S*",
  `\\b(?!(?:asp|vb|ado)\\.net|(?:socket|draw)\\.io|(?:monday|amazon|salesforce)\\.com)[\\w-]+(?:\\.[\\w-]+)*\\.${SITE}/\\S*`, // but not ASP.NET/C#
  "(?<![\\w.])@[a-z]\\w{2,}(?![\\w/])", // @mlopez
  "\\b(?:blog|site|web|url)\\s*:\\s*\\S+\\.\\S+",
  "\\b(?:linkedin|github|gitlab|twitter|portfolio|website|skype|discord|telegram)\\s*:\\s*(?:\\S*[\\d_./-]\\S*|\\S+(?=\\s*(?:$|[|·•])))", // GitHub: mlopez
].join("|");
const CONTACT = new RegExp(PIECES, "i");
const CONTACTS = new RegExp(PIECES, "gi");
const LABEL = /\b(?:e-?mail|phone|telephone|tel|mobile|cell|address|linkedin|github|gitlab|portfolio|website|twitter)\b\s*:?/gi;
const DOMAIN = new RegExp(`(?<=^|[|·•,\\s])[\\w-]+\\.${SITE}(?=\\s*(?:$|[|·•,]))`, "gi");

const PRONOUNS = /\(?\b(?:she|he|they|ze)\s*\/\s*(?:her|hers|him|his|them|theirs|they|she|he|zir)\b(?:\s*\/\s*[a-z]+)?\)?/gi;
const BORN = /\b(?:date of birth|dob|born on|birth ?date)\b.*/i;
// A home address. The number isn't a year, as in "2023 Union Square Hospitality".
const NUMBER = "\\b(?!(?:19|20)\\d\\d\\b)\\d+\\s+(?:[NSEW]\\.?\\s+)?(?:[A-Z0-9][\\w.]*\\s+){1,4}";
const UNIT = "(?:Apt|APT|apt|Unit|UNIT|unit|Suite|SUITE|#)\\.?\\s*(?:[A-Z]{0,2}-?\\d[\\w-]*|[A-Z])\\b"; // 4B, PH2, but not Unit Testing
const WAYS = "St|Street|Ave|Avenue|Rd|Road|Blvd|Boulevard|Dr|Drive|Ln|Lane|Ct|Court|Way|Pl|Place|Pkwy|Terrace";
const STREET = new RegExp(`${NUMBER}(?:${WAYS})\\b\\.?(?:,?\\s*${UNIT})?`, "g");
// At the top, where contact details stand, in any letters and with words that are also a firm's (Circle K) or a ward's (Unit).
const MORE_WAYS = `${WAYS}|Ter|Terr|Cir|Circle|Trl|Trail|Hwy|Sq|Square|Parkway|Highway|Loop|Run|Cove`.split("|").flatMap((w) => [w, w.toUpperCase(), w.toLowerCase()]).join("|");
const NUMBERED = "\\b\\d+\\s+(?:[NSEW]\\.?\\s+)?(?:[A-Z0-9][\\w.'’-]*\\s+){0,4}[A-Z0-9][\\w.'’-]*";
const HOME = new RegExp(`${NUMBERED}(?:\\s+(?:${MORE_WAYS})\\b\\.?(?:,?\\s*${UNIT})?|,?\\s+${UNIT})`, "g");
const DATED = new RegExp(`(?:${MONTH}|spring|summer|fall|autumn|winter|(?<!\\d)[-–—/])\\.?,?\\s*(?:19|20)\\d\\d\\b|\\b(?:19|20)\\d\\d\\s*[\\t–—-]`, "i");

const STATE = "(?:A[KLRZ]|C[AOT]|D[CE]|D\\.C\\.|FL|GA|HI|I[ADLN]|K[SY]|LA|M[ADEINOST]|N[CDEHJMVY]|O[HKR]|PA|RI|S[CD]|T[NX]|UT|V[AT]|W[AIVY]|Alabama|Alaska|Arizona|Arkansas|California|Colorado|Connecticut|Delaware|Florida|Georgia|Hawaii|Idaho|Illinois|Indiana|Iowa|Kansas|Kentucky|Louisiana|Maine|Maryland|Massachusetts|Michigan|Minnesota|Mississippi|Missouri|Montana|Nebraska|Nevada|New (?:Hampshire|Jersey|Mexico|York)|(?:North|South) (?:Carolina|Dakota)|Ohio|Oklahoma|Oregon|Pennsylvania|Rhode Island|Tennessee|Texas|Utah|Vermont|Virginia|Washington|West Virginia|Wisconsin|Wyoming)";
const TOWN = "(?:(?:Mc|Mac|De|La|Le|Du)[A-Z])?[A-Z]?[a-z.'’]+"; // (a word like QuickBooks isn't a town)
// "Dayton, OH", but not the OR of "Triage, OR, ER": a state with another item after it is part of a list
const PLACE = new RegExp(`\\b(?=[A-Z])${TOWN}(?:[ -](?=[A-Z])${TOWN}){0,3}, ${STATE}(?![\\w.])(?!\\s*,\\s*(?!US|U\\.S|United|remote|hybrid|on-?site)[A-Za-z])(?:,? \\d{5}(?:-\\d{4})?\\b)?(?:\\s*,?\\s*(?:USA?\\b|U\\.S\\.(?:A\\.)?|United States))?`, "g");

const TOWN_THERE = new RegExp(`\\b[A-Z][A-Za-z.'’]+(?:[ -][A-Z][A-Za-z.'’]+){0,3},? ${STATE}(?![\\w.])(?:,? \\d{5}(?:-\\d{4})?\\b)?`, "g"); // beside contact details: AUSTIN TX

const ROLES = "engineer|engineering|developer|analyst|nurse|manager|intern|internship|extern|designer|teacher|technician|technologist|student|assistant|specialist|accountant|scientist|consultant|associate|coordinator|representative|administrator|writer|operator|clerk|supervisor|director|officer|editor|tutor|mechanic|electrician|cashier|server|researcher|fellow|resume|résumé|curriculum|vitae|summary|objective|experience|education|skills|projects|profile|contact|about|references|languages|certifications|certified|registered|professional|technical";
const ROLE = new RegExp(`(?<![\\p{L}])(?:${ROLES})(?![\\p{L}])`, "iu");
const STUDY = "science|sciences|arts|nursing|business|administration|studies|economics|mathematics|psychology|biology|chemistry|physics|finance|accounting|marketing|bachelor|bachelors|master|masters|degree|minor|major|bs|ba|ms|ma|mba|phd";
// A school's own words are capitalised ("Tallis State University"), and a job or degree beside them is not part of it.
const OWN = `(?!(?:${`${ROLES}|${STUDY}`.split("|").filter((w) => !/^(?:technical|professional|registered|certified)$/.test(w)).flatMap((w) => [w[0]!.toUpperCase() + w.slice(1), w.toUpperCase()]).join("|")})\\b)`;
const CAMPUS = "(?:Amherst|Ann Arbor|Arlington|Asheville|Austin|Berkeley|Boulder|Chapel Hill|Charlotte|Chicago|Chico|College Park|College Station|Colorado Springs|Dallas|Davis|Dearborn|Denver|Duluth|Eau Claire|El Paso|Fresno|Fullerton|Greensboro|Hayward|Irvine|Knoxville|La Crosse|Las Vegas|Lincoln|Long Beach|Los Angeles|Madison|Merced|Milwaukee|Monterey Bay|Newark|New Brunswick|Northridge|Oshkosh|Pomona|Reno|Riverside|Sacramento|San Antonio|San Bernardino|San Diego|San Francisco|San Marcos|Santa Barbara|Santa Cruz|Stony Brook|Twin Cities|Urbana(?:[-–]Champaign)?|Whitewater)";
const FIELD = "(?:[A-Z][\\w.&]* (?:and |& )?){0,2}(?:Engineering|Sciences?|Studies|Management|Technology|Administration|Education)\\b";
const SCHOOL = new RegExp([
  `\\bCal(?:ifornia)? State(?: University)?,? (?:${CAMPUS}|LA|East Bay)\\b`,
  `(?:\\b${OWN}[A-Z][\\w.'’&-]* ){0,4}\\b(?:University|College|Institute|Academy|UNIVERSITY|COLLEGE|INSTITUTE|ACADEMY) (?:of|OF) (?:the |THE )?[A-Z][\\w.'’]*(?:(?:,? (?:at|AT) | - |[ -])(?=[A-Z])${OWN}(?!${FIELD})[A-Z][\\w.'’]*){0,4}(?:(?:, |[–—])${CAMPUS}\\b)?`,
  `(?:\\b${OWN}[A-Z][\\w.'’&-]* ){2,5}College\\b`, // but not "Taught College Algebra"
  `(?:\\b${OWN}[A-Z][\\w.'’&-]* ){1,5}(?:University|College(?! [A-Z][a-z])|High School|Academy|Polytechnic Institute|UNIVERSITY|COLLEGE|HIGH SCHOOL|ACADEMY)\\b(?:(?:,? at|,) (?:Austin|Dallas|Boulder|Denver|Chapel Hill|Ann Arbor|Urbana|Buffalo|Albany))?`,
  "\\bUC (?:Berkeley|Davis|Irvine|Merced|Riverside|San Diego|Santa Barbara|Santa Cruz)\\b",
  "\\b(?:Penn|Ohio|Michigan|Iowa|Kansas|Oklahoma|Oregon|Arizona|Florida|San Diego|San Jose|Fresno|Boise|Cal) State\\b(?! [A-Z])",
  "\\b(?:Georgia|Virginia|Texas|Michigan|Louisiana) Tech\\b(?! [A-Z])",
  "\\bCal Poly(?: Pomona| SLO)?\\b", "\\bUT (?:Austin|Dallas|Arlington|San Antonio)\\b", "\\bUMass(?: [A-Z][a-z]+)?\\b", "\\bUW[- ]Madison\\b",
  "\\b(?:MIT|UCLA|UCSD|UCSB|NYU|UIUC|UPenn|UChicago|UConn|Caltech|SUNY|CUNY)\\b(?![- ][Ll]icen)(?: (?:Buffalo|Albany|Binghamton|Stony Brook|Brooklyn|Hunter)\\b)?",
  "\\b(?:Stanford|Harvard|Yale|Princeton|Cornell|Dartmouth|Rutgers|Purdue|Duke|Vanderbilt|Johns Hopkins|Carnegie Mellon|Notre Dame)\\b(?! [A-Z])",
].join("|"), "g");

const HEADING = /^\W*(?:my\s+)?(?:resume|résumé|cv|curriculum vitae|contact(?: me| info(?:rmation)?| details)?|personal (?:details|information))\W*$/i;
const PARTICLE = /^(?:de|la|las|los|del|della|di|da|das|do|dos|du|le|van|von|der|den|ter|bin|binti|ibn|al|el|y|e)$/i;
const NAME_WORD = /^["“'(]?(?:(?:al|el|d|o)[-'’])?[\p{Lu}\p{Lo}][\p{L}\p{M}.'’-]*["”')]?$/u;
// Words that are names and also work or tools: by themselves they stay.
const WORD_TOO = /^(?:cook|baker|carpenter|mason|porter|driver|painter|butcher|barber|farmer|ruby|swift|grant|page|art|bill|may|will)$/i;
const TOPIC = /(?:ing|tion|ology|ics|istry|ment)$|^(?:data|web|cloud|software|machine|line|team|store|sales|customer|quality|product|project|computer|cook|baker|driver|porter)$/i;
const TOP = 8; // lines that may hold the name and contact details

const SECTION = /^\W*(?:(?:technical|core|key|professional|work|relevant)\s+)?(?:skills|education|experience|employment|summary|profile|objective|projects|certifications?|licen[sc]es?|languages|interests|activities|awards|contact|about(?: me)?)\W*$/i;
const NICKNAME = /^(\p{Lu}[\p{L}'’-]+(?: \p{Lu}\.?)?) \((\p{Lu}[\p{L}.'’-]*)\) (\p{Lu}[\p{L}'’-]+)/u;

/** The words of a line up to the first separator: "Maria Lopez | Boston" and "Maria Lopez (she/her)" give the name. */
const firstPart = (line: string) => (line.split(/\s*[,|·•–—(\t]\s*|\s-\s/)[0] ?? "").trim().split(/\s+/).filter(Boolean);

/** The name a résumé starts with, or "" when the line isn't one ("Maria Lopez, RN" is; "Data analyst" isn't). `sure`:
there are contact details near, so a name is expected. */
export function nameIn(line: string, sure = false): string {
  const turned = sure && /^(\p{Lu}[\p{L}'’-]+), (\p{Lu}[\p{L}'’-]*\p{Ll}[\p{L}'’-]*(?: \p{Lu}\.?)?)$/u.exec(line); // Lopez, Maria
  if (turned && !ROLE.test(line)) return turned[0];
  let words = firstPart(line);
  if (words.length === 1 && /^\p{Lo}{2,5}$/u.test(words[0]!)) return words[0]!; // 李伟
  const job = words.findIndex((w) => ROLE.test(w));
  if (job >= 0) { // Maria Lopez Software Engineer
    if (!sure || job < 2) return "";
    const middle = PARTICLE.test(words[1]!) || /^\p{Lu}\.?$/u.test(words[1]!);
    words = words.slice(0, Math.min(job, middle ? 3 : 2));
  }
  const ok = words.length >= 2 && words.length <= 6 && words.every((w) => NAME_WORD.test(w) || PARTICLE.test(w)) &&
    words.some((w) => NAME_WORD.test(w) && !PARTICLE.test(w)) &&
    (!PARTICLE.test(words.at(-1)!) || (sure && /^\p{Lu}/u.test(words.at(-1)!))); // Kim Le
  return ok && (sure || !words.some((w) => TOPIC.test(w))) ? words.join(" ") : "";
}

/** Letters alone, without accents: "José O'Neil" is "joseoneil". */
const plain = (s: string) => s.normalize("NFD").replace(/[^\p{L}]/gu, "").toLowerCase();

/** What stands before the @ of the first email address and at the end of the profile links near the top (`own`), and
before the @ of the other addresses, which may be a reference's. Not what stands after it: that is a school or a firm. */
function handlesIn(lines: string[]): { own: string[]; others: string[] } {
  const all = lines.join("\n");
  const [first, ...rest] = [...all.matchAll(/([\w.+-]{2,40})@[\w-]+\./g)].slice(0, 5).map((m) => m[1]!);
  const found = first ? [first] : [];
  for (const m of all.matchAll(/linkedin\.com\/in\/([\w%-]+)/gi)) found.push(m[1]!);
  for (const m of lines.slice(0, TOP).join("\n").matchAll(/(?:github|gitlab)\.(?:com|io)\/([\w-]+)|\b([\w-]+)\.(?:github\.io|dev|me|com)\b/gi)) found.push(m[1] ?? m[2]!);
  const usable = (handles: string[]) => [...new Set(handles.map(plain))].filter((h) =>
    h.length >= 4 && !/^(?:info|contact|hello|jobs?|admin|e?mail|resume|gmail|yahoo|outlook|hotmail|icloud|linkedin|github|gitlab|example)$/.test(h));
  return { own: usable(found), others: usable(rest) };
}

/** Which of these words a handle is put together from: "mlopez", "maria.lopez2" and "lopezm" are from Maria and Lopez. */
function madeFrom(handle: string, words: string[]): number[] {
  const rest = (left: string, free: number[], used: number[]): number[] | null => {
    if (!left || (left.length <= 4 && used.length >= 2 && handle.length - left.length >= 5)) return used; // mlopezrn
    for (const i of free) {
      let same = 0;
      while (same < words[i]!.length && words[i]![same] === left[same]) same++;
      for (const n of new Set([same, same - 1, 1])) {
        const got = n > 0 && n <= same ? rest(left.slice(n), free.filter((j) => j !== i), [...used, i]) : null;
        if (got) return got;
      }
    }
    return null;
  };
  const used = rest(handle, words.map((_, i) => i), []) ?? [];
  // One of them has to be there whole, or nearly: "smedina" isn't from Social Media.
  const plainly = used.some((i) => words[i]!.length > 2 && handle.includes(words[i]!.length > 5 ? words[i]!.slice(0, 5) : words[i]!));
  return (used.length > 1 && plainly) || (used.length === 1 && words[used[0]!] === handle) ? used : [];
}

/** The person's name as their own email address or profile link gives it away, wherever it stands in the text. */
function namesFrom(handles: string[], lines: string[]): string[] {
  const found = new Set<string>();
  // Two people may stand side by side, with a gap between them.
  for (const [n, piece] of lines.slice(0, 400).flatMap((line, n) => line.split("\t").map((piece) => [n, piece] as const))) {
    let words = firstPart(piece);
    if (words.length === 1 && firstPart(lines[n + 1] ?? "").length === 1) words = [words[0]!, ...firstPart(lines[n + 1]!)]; // MARIA over LOPEZ
    const job = words.findIndex((w) => ROLE.test(w));
    if (CONTACT.test(words.join(" ")) || job === 0) continue;
    words = words.slice(0, job > 0 ? job : 6);
    if (words.length > 5 || (words.length === 1 && n >= TOP)) continue;
    for (const handle of handles) {
      const used = madeFrom(handle, words.map(plain));
      if (!used.length) continue;
      const last = used.length === 1 && words.length <= 3 ? words.length - 1 : Math.max(...used, 0);
      const part = words.slice(0, last + 1).join(" ");
      const all = n < TOP ? nameIn(piece, true) : ""; // luisromero@ is only a part of Luis Romero Garcia
      found.add(all.startsWith(part) ? all : part);
    }
  }
  return [...found];
}

/** A name that the first line doesn't give: "maria lopez" in small letters, MARIA over LOPEZ, or below "Data Analyst". */
function nameBelow(top: string[], said: string[]): string {
  const work = (line: string) => ROLE.test(line) || line.split(" ").some((w) => TOPIC.test(w));
  // What the text says again beside other words is a skill: Power BI, full stack.
  const again = (words: string, flags: string) => {
    const same = new RegExp(`(?<!\\p{L})(?:${words})(?!\\p{L})`, flags);
    const alone = new RegExp(`^(?:${words})$`, flags); // "Maria Lopez, RN" and "Maria Lopez | Page 2" are the name again
    return said.some((l) => !CONTACT.test(l) && !alone.test(firstPart(l).join(" ")) && same.test(l) && /\p{L}/u.test(l.split(same).join("").replace(/\bpage\b/i, "")));
  };
  const small = top.find((l) => !HEADING.test(l) && !CONTACT.test(l)) ?? "";
  if (/^\p{Ll}[\p{L}'’-]+(?: \p{Ll}[\p{L}'’.-]*){1,2}$/u.test(small) && !work(small) && !again(small.split(" ").map(escaped).join("|"), "u")) return small;
  const oneOf = (l: string) => /^(?:(?:de|la|van|von|del|da|di) ){0,2}\p{L}[\p{L}'’-]+$/iu.test(l) && /^\p{Lu}/u.test(l);
  const [one, two] = [top[0] ?? "", top[1] ?? ""]; // Maria over Lopez
  if ([one, two].every((l) => oneOf(l) && !work(l) && !SECTION.test(l) && !again(escaped(l), "iu"))) return `${one} ${two}`;
  for (const [n, line] of top.slice(1, 3).entries()) {
    if (SECTION.test(top[n]!)) return "";
    const name = nameIn(line, true);
    if (name && !work(name) && !/,.*\p{Ll}/u.test(line) && !again(escaped(name), "iu")) return name;
  }
  return "";
}

const escaped = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

/** A part of a name as it may be written elsewhere: LOPEZ, Lopez. */
const cased = (part: string) =>
  [part, part.toUpperCase(), part.toLowerCase().replace(/(?<!\p{L})\p{L}/gu, (letter) => letter.toUpperCase())];

/** A résumé without what looks like who the person is: name, contact details, addresses, schools, places and dates.
What is left is what they can do, line by line. It goes by rules, so it can miss something in an unusual layout. */
export function clean(text: string): string {
  const lines = text.replace(/\S{200,}/g, " ").slice(0, 60_000) // a picture in the text would take minutes
    .normalize("NFKC").replace(/\r\n?/g, "\n").split("\n")
    .map((l) => l.trim().replace(/\s{2,}|\t/g, "\t").replace(/^(?:(?:full )?name\s*[:\t]|(?:resume|résumé|cv|curriculum vitae)(?: (?:of|for)\b:?|\s*[:–—-]))\s*/i, "")); // a wide gap keeps an employer on the left from the town on the right
  for (const [n, l] of lines.slice(0, 2 * TOP).entries()) { // Jonathan (Jon) Smith, but not Python (Django) Developer
    lines[n] = l.replace(NICKNAME, (all, first, nick, last) => (ROLE.test(last) ? all : `${first} "${nick}" ${last}`));
  }
  const said = lines.filter(Boolean);
  const top = said.slice(0, TOP);
  const sure = top.some((l) => CONTACT.test(l));
  const { own, others } = handlesIn(said);
  const names = namesFrom(own, said);
  if (!names.length) {
    const first = top.find((l) => !HEADING.test(l) && !(sure && CONTACT.test(l) && !nameIn(l, true))) ?? "";
    const name = nameIn(first, sure);
    const next = top[top.indexOf(first) + 1] ?? "";
    const over = ROLE.test(firstPart(first).join(" ")) && next.search(TOWN_THERE) !== 0 && nameIn(next, true); // "Junior Data Analyst" over Maria Lopez
    names.push((sure && (!name || over) && nameBelow(top, said)) || name);
  }
  names.push(...namesFrom(others, said));
  if (!names[0]) names.shift();
  const whole = names.length ? new RegExp(`(?<!\\p{L})(?:${names.map((n) => n.split(" ").map(escaped).join("\\s+")).join("|")})(?!\\p{L})`, "giu") : null;
  // With contact details near it is surely a name, so each part of it goes wherever it stands by itself.
  const parts = names.length && (sure || CONTACT.test(text.slice(0, 60_000)))
    ? [...new Set(names.flatMap((n) => n.match(/[\p{L}\p{M}'’-]{2,}/gu) ?? []).flatMap((p) => [p, ...p.split(/[-'’]/)]))]
      .filter((p) => p.length >= 2 && !PARTICLE.test(p) && !WORD_TOO.test(p))
    : [];
  const called = parts.length ? new RegExp(`(?<![\\p{L}])(?:${parts.flatMap(cased).map(escaped).join("|")})(?![\\p{L}])`, "gu") : null;
  // Beside contact details a part of it is also in the odd piece of a link, which may have run on to the next line.
  // Two parts in one word are its own address wherever it stands near the top: marialopez.netlify.app
  const long = parts.filter((p) => p.length >= 3);
  const handle = long.length ? new RegExp(`\\S*(?:${long.map(escaped).join("|")})\\S*`, "giu") : null;
  const inIt = (word: string) => long.filter((p) => word.toLowerCase().includes(p.toLowerCase())).length;
  const out: string[] = [];
  for (const [at, line] of lines.entries()) {
    let l = line.replace(PRONOUNS, " ").replace(BORN, " ");
    const high = top.includes(line);
    const reach = CONTACT.test(l);
    if (reach) l = l.replace(CONTACTS, " ");
    if (whole) l = l.replace(whole, " ");
    if (called) l = l.replace(called, " ");
    const ranOn = at > 0 && !/\s/.test(line) && CONTACT.test(lines[at - 1]!);
    if (handle && high) l = l.replace(handle, (w) => (((reach || ranOn) && /[\d_@/.-][\p{L}\d]/u.test(w)) || inIt(w) > 1 ? " " : w));
    if (high && (reach || !/\p{L}/u.test(l.replace(LABEL, "")) || !/\s/.test(l))) l = l.replace(LABEL, " ").replace(DOMAIN, " ");
    const near = high || // or in a list of contact details further down
      lines.slice(Math.max(0, at - 3), at + 4).some((x) => CONTACT.test(x));
    const lives = near && !DATED.test(l) && l.search(HOME) >= 0;
    if (lives) l = l.replace(HOME, " ");
    if ((high && reach) || lives || (near && l.replace(TOWN_THERE, "").trim() === "")) l = l.replace(TOWN_THERE, withoutPlace);
    l = l.replace(STREET, " ").replace(DATE, " ").replace(/ +/g, " ").replace(PLACE, withoutPlace).replace(SCHOOL, " ");
    l = l.replace(/^[^\p{L}\p{N}.]+/u, "").replace(/\s*[|·•▪]\s*/g, ", ").replace(/(?:\s*[,–—-]\s*){2,}/g, ", ");
    l = l.replace(/\(\s*[,–—/-]*\s*\)/g, " ").replace(/\s+([,;:.)](?:\s|$))/g, "$1").replace(/,(?:\s*,)+/g, ",").replace(/,\s*([.:;])(?=\s|$)/g, "$1");
    l = l.replace(/\s+/g, " ").replace(/^[\s,–—-]+|[\s,–—-]+$/g, "");
    // What is left beside contact details is a skill or a job, or letters like RN; otherwise it is where they live.
    if (high && reach && l.split(" ").length <= 3 && !ROLE.test(l) && !/^(?:[A-Z][A-Z.]{1,5}(?:, |$))+/.test(l)) l = "";
    if (l || (!line && out.at(-1))) out.push(l);
  }
  return out.join("\n").trim();
}

/** "Nurse Extern Dayton, OH" without the town; a title before a state-like word ("Medical Assistant, MA") stays. */
function withoutPlace(found: string): string {
  const words = found.split(" ");
  const job = Math.max(...words.map((w, i) => (ROLE.test(w) ? i : -1)));
  if (job < 0) return " ";
  return words[job]!.endsWith(",") ? found : `${words.slice(0, job + 1).join(" ")} `;
}

/** The two texts as they are sent, cut to what the server takes. */
export function fitted({ resume, want }: Mine): Mine {
  const cut = (text: string, most: number) => text.slice(0, most).replace(/[\uD800-\uDBFF]$/, ""); // not half an emoji
  const mine = { resume: cut(resume.trim(), MAX_RESUME), want: cut(want.trim(), MAX_WANT) };
  while (new TextEncoder().encode(JSON.stringify(mine)).length > MAX_BYTES) mine.resume = cut(mine.resume, mine.resume.length - 500);
  return mine;
}

/** Fetch the part that reads PDFs, for someone who seems about to choose a file. */
export function warmUp() {
  void import("./pdf.ts").catch(() => {}); // readFile() says so if it can't be had
}

/** The text of a PDF, Word (.docx) or plain text file. What kind it is comes from what is in it, not from its name. */
export async function readFile(file: Blob): Promise<string> {
  if (file.size > MAX_FILE) throw new FileProblem("That file is over 10 MB. Choose a smaller one.");
  const data = new Uint8Array(await file.arrayBuffer());
  const starts = (...bytes: number[]) => bytes.every((b, i) => data[i] === b);
  let text: string;
  try {
    if (starts(0x25, 0x50, 0x44, 0x46)) text = await (await import("./pdf.ts")).pdfText(data); // loaded only when needed
    else if (starts(0x50, 0x4b)) text = await docxText(data);
    else if (starts(0xd0, 0xcf) || starts(0x7b, 0x5c, 0x72, 0x74, 0x66)) throw new FileProblem("That is an older Word file. Save it as PDF or .docx and choose that.");
    else text = new TextDecoder("utf-8", { fatal: true }).decode(data);
  } catch (e) {
    if (e instanceof FileProblem) throw e;
    throw new FileProblem("That file couldn't be read. Try a PDF or .docx.");
  }
  if (text.replace(/\s/g, "").length < 100) throw new FileProblem("There is hardly any text in that file; it may be a picture. Try the Word file it was made from, or a PDF saved from it.");
  return text;
}

const MAX_UNPACKED = 20 * 1024 * 1024; // a small file can unpack to a huge one

/** The document without these elements. (A tag that closes itself, as for a deleted paragraph mark, holds nothing.) */
function without(xml: string, name: string): string {
  let out = "";
  let at = 0;
  for (const tag of xml.matchAll(new RegExp(`<${name}(?:\\s[^<>]*)?>`, "g"))) {
    if (tag.index < at || tag[0].endsWith("/>")) continue;
    const end = xml.indexOf(`</${name}>`, tag.index);
    if (end < 0) break;
    out += xml.slice(at, tag.index);
    at = end + name.length + 3;
  }
  return out + xml.slice(at);
}

/** The text of a .docx: a zip file with the document as XML inside. */
export async function docxText(data: Uint8Array): Promise<string> {
  const xml = new TextDecoder().decode(await unzipped(data, "word/document.xml"));
  // What was struck out in tracked changes, and the second copy of a text box for old programs.
  const said = without(without(xml, "w:del"), "mc:Fallback")
    .replace(/<(wp:posOffset|wp:align|wp14:pct\w+|w:instrText)\b[^<>]*>[^<]*<\/\1>/g, "") // where a shape stands, field codes
    .replace(/<\/w:p>|<w:(?:br|cr)\b[^<>]*>/g, "\n")
    .replace(/<w:tab\b[^<>]*>|<\/w:tc>/g, "\t")
    .replace(/<[^<>]*>/g, "");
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
  throw new FileProblem("That isn't a Word document. Try a PDF or .docx.");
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
