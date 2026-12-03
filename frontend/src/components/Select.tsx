import {
  Children,
  isValidElement,
  useEffect,
  useId,
  useLayoutEffect,
  useRef,
  useState,
  type KeyboardEvent,
  type ReactElement,
  type ReactNode,
} from "react";
import { CheckIcon, ChevronIcon } from "./Icons";

/**
 * Every dropdown (see DROPDOWNS in tokens.css). It looks like a text field with the standard
 * chevron and opens Enterprise Data & Knowledge Portal's own list: a white panel under the field, about eight rows tall
 * and then scrolling, the chosen row ticked, the row under the pointer or keyboard highlighted.
 * The operating system's menus are never used, so every dropdown looks the same everywhere.
 *
 * Use it like a <select>: <option value=…> children, `value`, and `onChange` receiving
 * `{ target: { value } }`. Keyboard: Enter / Space / ↓ open; ↑ ↓ Home End move; Enter picks;
 * Esc or Tab closes; typing jumps to the first option starting with what was typed.
 */
interface Props {
  value: string | number;
  onChange: (e: { target: { value: string } }) => void;
  children: ReactNode;
  disabled?: boolean;
  compact?: boolean; // 32px tall, only for the pager
  "aria-label"?: string;
  id?: string;
}

interface Opt {
  value: string;
  label: ReactNode;
  text: string;
}

const ROW = 36; // px, one row of the list
const ROWS = 8; // rows shown before the list scrolls

function readOptions(children: ReactNode): Opt[] {
  const out: Opt[] = [];
  Children.forEach(children, (child) => {
    if (!isValidElement(child)) return;
    const el = child as ReactElement<{ value?: string | number; children?: ReactNode }>;
    const label = el.props.children;
    const text = Children.toArray(label).join("");
    out.push({ value: String(el.props.value ?? text), label, text });
  });
  return out;
}

export function Select({ value, onChange, children, disabled = false, compact = false, id, ...rest }: Props) {
  const options = readOptions(children);
  const current = Math.max(0, options.findIndex((o) => o.value === String(value)));
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(current);
  const [place, setPlace] = useState<{ left: number; width: number; top?: number; bottom?: number } | null>(null);
  const button = useRef<HTMLButtonElement>(null);
  const list = useRef<HTMLUListElement>(null);
  const typed = useRef({ text: "", at: 0 });
  const listId = useId();

  function show() {
    if (disabled) return;
    setActive(current);
    setOpen(true);
  }

  function pick(i: number) {
    setOpen(false);
    button.current?.focus();
    if (options[i] && options[i].value !== String(value)) onChange({ target: { value: options[i].value } });
  }

  // Place the list under the field (or above it when there's no room below), on top of
  // everything, so a pop-up's scrolling body never cuts it off.
  useLayoutEffect(() => {
    if (!open || !button.current) return;
    const r = button.current.getBoundingClientRect();
    const height = Math.min(options.length, ROWS) * ROW + 8;
    const below = window.innerHeight - r.bottom;
    setPlace(
      below >= height + 8 || below >= r.top
        ? { left: r.left, width: r.width, top: r.bottom + 4 }
        : { left: r.left, width: r.width, bottom: window.innerHeight - r.top + 4 },
    );
  }, [open, options.length]);

  // Keep the highlighted row in view.
  useEffect(() => {
    if (!open) return;
    list.current?.querySelector<HTMLElement>(`[data-index="${active}"]`)?.scrollIntoView({ block: "nearest" });
  }, [open, active, place]);

  // Close on a click elsewhere, or when the page or pop-up scrolls underneath.
  useEffect(() => {
    if (!open) return;
    const away = (e: Event) => {
      const t = e.target as Node;
      if (!list.current?.contains(t) && !button.current?.contains(t)) setOpen(false);
    };
    const scrolled = (e: Event) => {
      if (!list.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", away);
    window.addEventListener("scroll", scrolled, true);
    window.addEventListener("resize", () => setOpen(false), { once: true });
    return () => {
      document.removeEventListener("mousedown", away);
      window.removeEventListener("scroll", scrolled, true);
    };
  }, [open]);

  function keys(e: KeyboardEvent<HTMLButtonElement>) {
    const stop = () => {
      e.preventDefault();
      e.stopPropagation(); // Esc must not also close the pop-up this sits in
    };
    if (!open) {
      if (["Enter", " ", "ArrowDown", "ArrowUp"].includes(e.key)) {
        stop();
        show();
      }
      return;
    }
    if (e.key === "Escape") return void (stop(), setOpen(false));
    if (e.key === "Tab") return setOpen(false);
    if (e.key === "ArrowDown") return void (stop(), setActive((a) => Math.min(options.length - 1, a + 1)));
    if (e.key === "ArrowUp") return void (stop(), setActive((a) => Math.max(0, a - 1)));
    if (e.key === "Home") return void (stop(), setActive(0));
    if (e.key === "End") return void (stop(), setActive(options.length - 1));
    if (e.key === "Enter" || e.key === " ") return void (stop(), pick(active));
    if (e.key.length === 1) {
      const now = Date.now();
      typed.current = { text: (now - typed.current.at < 700 ? typed.current.text : "") + e.key.toLowerCase(), at: now };
      const hit = options.findIndex((o) => o.text.toLowerCase().startsWith(typed.current.text));
      if (hit >= 0) setActive(hit);
    }
  }

  return (
    <span className={compact ? "select select--compact" : "select"}>
      <button
        ref={button}
        id={id}
        type="button"
        className="select__field"
        role="combobox"
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-controls={open ? listId : undefined}
        aria-activedescendant={open ? `${listId}-${active}` : undefined}
        aria-label={rest["aria-label"]}
        disabled={disabled}
        onClick={() => (open ? setOpen(false) : show())}
        onKeyDown={keys}
      >
        <span className="select__value">{options[current]?.label}</span>
        <ChevronIcon dir="down" />
      </button>
      {open && place && (
        // preventDefault: the list sits inside the field's <label>, and a click in a label "clicks"
        // its control too — the field — which would open the list again right after a pick.
        <ul ref={list} id={listId} role="listbox" className="select__list" onClick={(e) => e.preventDefault()}
          style={{ left: place.left, top: place.top, bottom: place.bottom, minWidth: place.width, maxHeight: ROWS * ROW + 8 }}>
          {options.map((o, i) => (
            <li key={o.value} id={`${listId}-${i}`} data-index={i} role="option" aria-selected={i === current}
              className={i === active ? "select__option select__option--active" : "select__option"}
              onMouseEnter={() => setActive(i)} onMouseDown={(e) => e.preventDefault()} onClick={() => pick(i)}>
              <span className="select__tick">{i === current && <CheckIcon />}</span>
              {o.label}
            </li>
          ))}
        </ul>
      )}
    </span>
  );
}
