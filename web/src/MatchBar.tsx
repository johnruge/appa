// Matching jobs to a résumé: the line under the search. Choosing a file is all it takes; there is nothing to check or fill
// in first.
import { type ChangeEvent, type FormEvent, useEffect, useId, useRef, useState } from "react";
import { clean, FileProblem, MAX_RESUME, MAX_WANT, type Mine, readFile, warmUp } from "./resume.ts";

type Props = {
  mine: Mine | null;
  on: boolean; // the list is in best-match order
  sort: (match: boolean) => void;
  keep: (mine: Mine | null) => void;
};

/** A button to choose a résumé; with one, the order of the list, a line to say more, and a way to change or remove it. */
export function MatchBar({ mine, on, sort, keep }: Props) {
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
      refocus();
    } catch (problem) {
      if (mine !== turn.current) return;
      setSaid({ text: problem instanceof FileProblem ? problem.message : "That file couldn't be read.", bad: true });
    }
  }

  /** Forget the résumé, also one that is still being read. */
  function remove() {
    turn.current++;
    setSaid(null);
    keep(null);
    refocus();
  }

  /** Match again with what the person added. */
  function add(e: FormEvent) {
    e.preventDefault();
    if (mine) keep({ ...mine, want });
  }

  const pick = { type: "button" as const, onClick: () => file.current?.click(), onPointerEnter: warmUp, onFocus: warmUp };
  return (
    <div className="match">
      <input ref={file} type="file" hidden accept=".pdf,.docx,.txt,.md,application/pdf,text/plain" aria-label="Résumé file" onChange={choose} />
      {mine
        ? <>
            <div className="order" role="group" aria-label="Order of the jobs">
              <button ref={button} type="button" aria-pressed={on} onClick={() => sort(true)}>Best match</button>
              <button type="button" aria-pressed={!on} onClick={() => sort(false)}>Newest</button>
            </div>
            <form className="want" onSubmit={add}>
              <label className="unseen" htmlFor={id}>What kind of job do you want? (optional)</label>
              <input id={id} value={want} maxLength={MAX_WANT} autoComplete="off" enterKeyHint="go"
                placeholder="Want something specific? ML inference engineer…" onChange={(e) => setWant(e.target.value)} />
              {want.trim() !== mine.want && <button type="submit" className="boxed">Update</button>}
            </form>
            <span className="file small">
              <button className="quiet" {...pick}>{mine.resume ? "Change résumé" : "Add your résumé"}</button>
              <button type="button" className="quiet" onClick={remove}>Remove</button>
            </span>
          </>
        : <button ref={button} className="pill" data-on {...pick}>Match my résumé</button>}
      <p role="status" className={said?.bad ? "small problem" : "small"}>{said?.text ?? (mine ? "" : ABOUT)}</p>
    </div>
  );
}

const ABOUT = "PDF or Word, read on your device. We take out what looks like your name and contact details, and send only the rest to find your jobs. It isn't stored on our server; this browser remembers it until you remove it.";
