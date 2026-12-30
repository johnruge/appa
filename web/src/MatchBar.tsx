// Matching jobs to a résumé: the line under the search that offers it, or says it is on, and the panel to add one.
import { type ChangeEvent, type ClipboardEvent, type FormEvent, useId, useRef, useState } from "react";
import { Sheet } from "./FilterBar.tsx";
import { clean, FileProblem, MAX_RESUME, MAX_WANT, type Mine, readFile } from "./resume.ts";

type Props = {
  mine: Mine | null;
  on: boolean; // the list is in best-match order
  sort: (match: boolean) => void;
  keep: (mine: Mine | null) => void;
};

/** What the matching goes by, in a few words. */
export function goesBy({ resume, want }: Mine): string {
  if (resume && want) return `your résumé and “${want}”`;
  return resume ? "your résumé" : `“${want}”`;
}

/** The line under the search: a button to add a résumé; with one, the order of the list and a way to change it. */
export function MatchBar({ mine, on, sort, keep }: Props) {
  const [open, setOpen] = useState(false);
  const bar = useRef<HTMLDivElement>(null);
  const closed = () => {
    setOpen(false);
    // The button that opened the panel may have made way for another: the focus goes to the one that is there now.
    requestAnimationFrame(() => bar.current?.querySelector<HTMLButtonElement>("[aria-haspopup]")?.focus());
  };
  return (
    <div className="match" ref={bar}>
      {mine
        ? <>
            <div className="order" role="group" aria-label="Order of the jobs">
              <button type="button" aria-pressed={on} onClick={() => sort(true)}>Best match</button>
              <button type="button" aria-pressed={!on} onClick={() => sort(false)}>Newest</button>
            </div>
            <p className="small">{on ? `Matched to ${goesBy(mine)}.` : `Best match goes by ${goesBy(mine)}.`}</p>
            <button type="button" className="quiet" aria-haspopup="dialog" onClick={() => setOpen(true)}>Change</button>
          </>
        : <>
            <button type="button" className="pill" aria-haspopup="dialog" onClick={() => setOpen(true)}>Match my résumé</button>
            <p className="small">Puts the jobs that fit you first. The file stays on your device.</p>
          </>}
      {open && <Panel mine={mine} keep={keep} onClose={closed} />}
    </div>
  );
}

const TAKEN_OUT = "We took out what looks like your name, contact details, schools, places and dates. Check the text below and delete anything left.";

/** The panel: what kind of job, the résumé as a file or as text, and what becomes of it. What the box shows is what is
sent: the text is cleaned when it comes in, never after. */
function Panel({ mine, keep, onClose }: { mine: Mine | null; keep: (mine: Mine | null) => void; onClose: () => void }) {
  const [want, setWant] = useState(mine?.want ?? "");
  const [resume, setResume] = useState(mine?.resume ?? "");
  const [said, setSaid] = useState<{ text: string; bad?: boolean } | null>(null);
  const [reading, setReading] = useState(false);
  const file = useRef<HTMLInputElement>(null);
  const id = useId();
  const nothing = !resume.trim() && !want.trim();

  /** Read the chosen file here and show what is left of it. */
  async function choose(e: ChangeEvent<HTMLInputElement>) {
    const chosen = e.target.files?.[0];
    e.target.value = ""; // so that the same file can be chosen again
    if (!chosen) return;
    setReading(true);
    setSaid({ text: "Reading the file…" });
    try {
      setResume(clean(await readFile(chosen)).slice(0, MAX_RESUME));
      setSaid({ text: TAKEN_OUT });
    } catch (problem) {
      setSaid({ text: problem instanceof FileProblem ? problem.message : "That file couldn't be read.", bad: true });
    }
    setReading(false);
  }

  /** Clean a pasted résumé before it lands in the box. A few words are put in as they are. */
  function paste(e: ClipboardEvent<HTMLTextAreaElement>) {
    const text = e.clipboardData.getData("text/plain");
    if (text.length < 200 && !/\n.*\S/.test(text.trim())) return;
    e.preventDefault();
    const { selectionStart, selectionEnd } = e.currentTarget;
    setResume((resume.slice(0, selectionStart) + clean(text, !resume.slice(0, selectionStart).trim()) + resume.slice(selectionEnd)).slice(0, MAX_RESUME));
    setSaid({ text: TAKEN_OUT });
  }

  return (
    <Sheet title="Match my résumé" full onClose={onClose} foot={(done) => (
      <div className="foot">
        {mine ? <button type="button" className="quiet" onClick={() => { keep(null); done(); }}>Remove</button> : <span />}
        <button type="submit" form={id} className="pill" data-on disabled={nothing || reading}>Show my matches</button>
      </div>
    )}>
      <form id={id} className="mine" onSubmit={(e: FormEvent<HTMLFormElement>) => {
        e.preventDefault();
        keep({ want, resume });
        e.currentTarget.closest("dialog")?.close(); // the browser gives the focus back to the button that opened it
      }}>
        <label htmlFor={`${id}-want`}>What kind of job do you want?</label>
        <input id={`${id}-want`} value={want} maxLength={MAX_WANT} autoComplete="off" placeholder="ML inference engineer, data analyst"
          onChange={(e) => setWant(e.target.value)} aria-describedby={`${id}-want-note`} />
        <p id={`${id}-want-note`} className="small">Your own words, as narrow as you like. It helps the matches a lot.</p>

        <label htmlFor={`${id}-resume`}>Your résumé</label>
        <div className="file">
          <button type="button" className="boxed" disabled={reading} onClick={() => file.current?.click()}>Choose a file</button>
          <span className="small">PDF, Word (.docx) or text, or paste it below</span>
          <input ref={file} type="file" hidden accept=".pdf,.docx,.txt,.md,application/pdf,text/plain" aria-label="Résumé file" onChange={choose} />
        </div>
        <p role="status" className={said?.bad ? "small problem" : "small"}>{said?.text}</p>
        <textarea id={`${id}-resume`} value={resume} rows={12} spellCheck={false} placeholder="Paste your résumé here"
          onPaste={paste} onChange={(e) => setResume(e.target.value)} />
        <p className="small">
          The file is read on your device and never sent. The text above is sent to put the jobs in order, just as you see
          it; our server doesn't store it. It stays in this browser until you remove it.
        </p>
      </form>
    </Sheet>
  );
}
