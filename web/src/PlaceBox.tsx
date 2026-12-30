// The location box: type a city, state or country and pick one of the places that have open jobs.
import { type KeyboardEvent, useId, useMemo, useState } from "react";
import { formatCount } from "./format.ts";
import { MAX_PLACES, type Place, placeKind, placeName, suggest } from "./places.ts";

type Props = { places: Place[]; chosen: string[]; onAdd: (place: string) => void };

/** A text box with a list of matching places under it (a combobox): arrows move, Enter or a click picks. */
export function PlaceBox({ places, chosen, onAdd }: Props) {
  const [text, setText] = useState("");
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const list = useId();
  const options = useMemo(() => suggest(places, text, chosen), [places, text, chosen]);
  const full = chosen.length >= MAX_PLACES;
  const shown = open && !full && places.length > 0 && text.trim() !== ""; // before that, the usual places are listed under the box

  function pick(p: Place) {
    onAdd(p.place);
    setText("");
    setActive(0);
    setOpen(false); // typing again opens it
  }

  function key(e: KeyboardEvent<HTMLInputElement>) {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      setOpen(true);
      if (options.length) setActive((i) => (i + (e.key === "ArrowDown" ? 1 : -1) + options.length) % options.length);
    } else if (e.key === "Enter") {
      e.preventDefault(); // the box is inside no form, but Enter must never submit the search
      const p = options[active];
      if (shown && p) pick(p);
    } else if (e.key === "Escape" && shown) {
      e.preventDefault(); // the first Escape closes the list, the next one the filter's choices
      setOpen(false);
    }
  }

  return (
    <span className="place-box">
      <input
        className="place"
        type="text"
        role="combobox"
        aria-label="Add a location: city, state or country"
        aria-expanded={shown && options.length > 0}
        aria-controls={list}
        aria-autocomplete="list"
        aria-activedescendant={shown && options[active] ? `${list}-${active}` : undefined}
        placeholder={full ? `Up to ${MAX_PLACES} places` : chosen.length ? "Add another…" : "City, state or country"}
        disabled={full}
        value={text}
        maxLength={60}
        autoComplete="off"
        spellCheck={false}
        onChange={(e) => {
          setText(e.target.value);
          setActive(0);
          setOpen(true);
        }}
        onFocus={() => setOpen(true)}
        onBlur={() => setOpen(false)}
        onKeyDown={key}
      />
      {shown && options.length > 0 && (
        <ul className="suggestions" role="listbox" id={list} aria-label="Places with open jobs">
          {options.map((p, i) => (
            <li key={p.place} id={`${list}-${i}`} role="option" aria-selected={i === active}
              // mousedown, not click: a click would blur the box first and close the list
              onMouseDown={(e) => {
                e.preventDefault();
                pick(p);
              }}
              onMouseEnter={() => setActive(i)}>
              <span>{placeName(p.place)}</span>
              <span className="small">{placeKind(p.place)} · {formatCount(p.jobs)}</span>
            </li>
          ))}
        </ul>
      )}
      {shown && options.length === 0 && (
        <span className="suggestions empty small" role="status">No open jobs there yet</span>
      )}
    </span>
  );
}
