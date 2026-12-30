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
  const reading = said !== null && !said.bad;
  useEffect(() => setWant(mine?.want ?? ""), [mine]); // also when it was changed in another tab

  /** Read the chosen file here, take out who the person is, and match. */
  async function choose(e: ChangeEvent<HTMLInputElement>) {
    const chosen = e.target.files?.[0];
    e.target.value = ""; // so that the same file can be chosen again
    if (!chosen) return;
    setSaid({ text: "Reading your résumé…" });
    try {
      const resume = clean(await readFile(chosen)).slice(0, MAX_RESUME);
      if (!resume) throw new FileProblem("There is nothing to match in that file. Try another one.");
      keep({ want, resume });
      setSaid(null);
      requestAnimationFrame(() => button.current?.focus()); // the button that was pressed may be gone
    } catch (problem) {
      setSaid({ text: problem instanceof FileProblem ? problem.message : "That file couldn't be read.", bad: true });
    }
  }

  /** Match again with what the person added. */
  function add(e: FormEvent) {
    e.preventDefault();
    if (mine) keep({ ...mine, want });
  }

  const pick = { type: "button" as const, disabled: reading, onClick: () => file.current?.click(), onPointerEnter: warmUp, onFocus: warmUp };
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
              <button type="button" className="quiet" onClick={() => { setSaid(null); keep(null); }}>Remove</button>
            </span>
          </>
        : <button ref={button} className="pill" data-on {...pick}>Match my résumé</button>}
      <p role="status" className={said?.bad ? "small problem" : "small"}>{said?.text ?? (mine ? "" : ABOUT)}</p>
    </div>
  );
}

const ABOUT = "PDF or Word. The file stays on your device: we take out your name and contact details, and use only your skills and experience to find your jobs.";
