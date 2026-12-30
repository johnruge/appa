// Matching jobs to a résumé: a button beside the search, with a small pop-up. Choosing a file is all it takes; there is
// nothing to check or fill in first.
import { type ChangeEvent, type FormEvent, useEffect, useId, useRef, useState } from "react";
import { Opener } from "./FilterBar.tsx";
import { Icon } from "./parts.tsx";
import { clean, FileProblem, MAX_RESUME, MAX_WANT, type Mine, readFile, warmUp } from "./resume.ts";

type Props = {
  mine: Mine | null;
  on: boolean; // the list is in best-match order
  sort: (match: boolean) => void;
  keep: (mine: Mine | null) => void;
};

/** A button that opens the choice of a file; with a résumé, also the order of the list, and in the pop-up a line to say
more and a way to change or remove it. */
export function MatchBar({ mine, on, sort, keep }: Props) {
  const [open, setOpen] = useState(false);
  const [said, setSaid] = useState<{ text: string; bad?: boolean } | null>(null);
  const [want, setWant] = useState(mine?.want ?? "");
  const file = useRef<HTMLInputElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const id = useId();
  const turn = useRef(0); // which reading of a file counts: a newer one, Remove or leaving the page ends the others
  const latest = useRef({ want, keep }); // as they are once a file is read, which may be after more typing
  latest.current = { want, keep };
  useEffect(() => setWant(mine?.want ?? ""), [mine]); // also when it was changed in another tab
  useEffect(() => () => void turn.current++, []);

  /** The button that was pressed may be gone: go on from the one in its place, unless the person is elsewhere by now. */
  function refocus() {
    requestAnimationFrame(() => {
      if (document.activeElement === document.body) button.current?.focus();
    });
  }

  /** Read the chosen file here, take out who the person is, and match. */
  async function choose(e: ChangeEvent<HTMLInputElement>) {
    const chosen = e.target.files?.[0];
    e.target.value = ""; // so that the same file can be chosen again
    if (!chosen) return;
    const mine = ++turn.current;
    setSaid({ text: "Reading your résumé…" });
    try {
      const text = await readFile(chosen);
      if (mine !== turn.current) return;
      const resume = clean(text).slice(0, MAX_RESUME);
      if (!resume) throw new FileProblem("There is nothing to match in that file. Try another one.");
      latest.current.keep({ want: latest.current.want, resume });
      setSaid(null);
      setOpen(false);
      refocus();
    } catch (problem) {
      if (mine !== turn.current) return;
      setSaid({ text: problem instanceof FileProblem ? problem.message : "That file couldn't be read.", bad: true });
      setOpen(true); // it may have been closed while the file was read
    }
  }

  /** Forget the résumé, also one that is still being read. */
  function remove() {
    turn.current++;
    setSaid(null);
    setOpen(false);
    keep(null);
    refocus();
  }

  /** Match again with what the person added. */
  function add(e: FormEvent) {
    e.preventDefault();
    if (!mine) return;
    keep({ ...mine, want });
    setOpen(false);
    refocus();
  }

  const pick = { type: "button" as const, onClick: () => file.current?.click(), onPointerEnter: warmUp, onFocus: warmUp };
  return (
    <div className="match">
      <input ref={file} type="file" hidden accept=".pdf,.docx,.txt,.md,application/pdf,text/plain" aria-label="Résumé file" onChange={choose} />
      {mine && (
        <div className="order" role="group" aria-label="Order of the jobs">
          <button type="button" aria-pressed={on} onClick={() => sort(true)}>Best match</button>
          <button type="button" aria-pressed={!on} onClick={() => sort(false)}>Newest</button>
        </div>
      )}
      <Opener label={mine ? "My résumé" : "Match my résumé"} open={open} end onClose={() => setOpen(false)} button={
        <button ref={button} type="button" className="pill" data-on={!mine || undefined} aria-haspopup="dialog" aria-expanded={open}
          onClick={() => setOpen(!open)}>
          {mine ? <>My résumé<Icon name="arrow" /></> : "Match my résumé"}
        </button>
      }>
        <div className="resume">
          {mine
            ? <form onSubmit={add}>
                <label htmlFor={id}>Want something specific?</label>
                <div className="want">
                  <input id={id} value={want} maxLength={MAX_WANT} autoComplete="off" enterKeyHint="go"
                    placeholder="ML inference engineer" onChange={(e) => setWant(e.target.value)} />
                  <button type="submit" className="boxed" disabled={want.trim() === mine.want}>Update</button>
                </div>
              </form>
            : <>
                <p>See the jobs that fit you best first.</p>
                <button className="pill" data-on {...pick}>Choose a PDF or Word file</button>
              </>}
          {said && <p role="status" className={said.bad ? "small problem" : "small"}>{said.text}</p>}
          <p className="small">{mine ? KEPT : PRIVATE}</p>
        </div>
        {mine && (
          <div className="foot">
            <button type="button" className="quiet" onClick={remove}>Remove</button>
            <button className="boxed" {...pick}>{mine.resume ? "Change résumé" : "Add your résumé"}</button>
          </div>
        )}
      </Opener>
    </div>
  );
}

const PRIVATE = "Your file stays on this device. We take out what looks like your name and contact details, use the rest to find your jobs, and don't store it.";
const KEPT = "Your résumé is kept only in this browser, until you remove it.";
