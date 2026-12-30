// The least pay a year, as an amount to type or to step up and down. Empty means any pay.
import { type KeyboardEvent, useState } from "react";
import { MAX_SALARY } from "./filters.ts";
import { Icon } from "./parts.tsx";

const STEP = 5_000;
const START = 50_000; // where the first step up from any pay lands

/** An amount the way people type it: "85000", "$85,000", "85k" and "85" are all 85,000. Empty or zero is null (any pay), and
undefined is something that can't be read. */
export function readPay(text: string): number | null | undefined {
  const typed = /^(\d{0,8})(k?)$/.exec(text.replace(/[$,\s]/g, "").toLowerCase());
  if (!typed || (!typed[1] && typed[2])) return undefined;
  const n = Number(typed[1]);
  return n === 0 ? null : Math.min(typed[2] || n < 1000 ? n * 1000 : n, MAX_SALARY);
}

/** The amount one step up or down, on a round 5,000. Below the first step is any pay. */
export function stepPay(n: number | null, up: boolean): number | null {
  if (n === null) return up ? START : null;
  if (up) return Math.min((Math.floor(n / STEP) + 1) * STEP, MAX_SALARY);
  return (Math.ceil(n / STEP) - 1) * STEP || null;
}

const written = (n: number | null) => (n === null ? "" : n.toLocaleString("en-US"));

/** The amount between a minus and a plus. What is typed applies on Enter or when the box is left; a step applies at once. */
export function PayBox({ value, onChange }: { value: number | null; onChange: (n: number | null) => void }) {
  const [text, setText] = useState(written(value));
  const [shown, setShown] = useState(value);
  // Reset, Back and links change the amount, and the box must follow.
  if (value !== shown) {
    setShown(value);
    setText(written(value));
  }
  const typed = text === written(value) ? value : readPay(text) ?? null;

  function apply(n: number | null) {
    setText(written(n));
    if (n !== value) onChange(n);
  }
  function settle() {
    if (text !== written(value)) apply(readPay(text) === undefined ? value : typed);
  }
  function key(e: KeyboardEvent) {
    if (e.key === "Enter") settle();
    if (e.key !== "ArrowUp" && e.key !== "ArrowDown") return;
    e.preventDefault();
    apply(stepPay(typed, e.key === "ArrowUp"));
  }
  return (
    <div className="amount">
      <span className="stepper">
        <button type="button" aria-label="Lower the pay" disabled={typed === null} onClick={() => apply(stepPay(typed, false))}><Icon name="minus" /></button>
        <span className="money">
          <span aria-hidden="true">$</span>
          <input type="text" inputMode="numeric" aria-label="Least pay, in dollars a year" placeholder="Any" value={text} maxLength={12} autoComplete="off"
            onChange={(e) => setText(e.target.value)} onBlur={settle} onKeyDown={key} />
        </span>
        <button type="button" aria-label="Raise the pay" onClick={() => apply(stepPay(typed, true))}><Icon name="plus" /></button>
      </span>
      <span className="small">a year or more</span>
    </div>
  );
}
