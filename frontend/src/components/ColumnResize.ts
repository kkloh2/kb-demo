/**
 * Resizable columns for every table (TABLES rule 6 in tokens.css): drag the divider at the right
 * edge of a header cell. The column grows and its right-hand neighbour shrinks by the same amount,
 * so the table keeps its width and never needs a horizontal scrollbar. Double-click a divider to
 * share the two columns' width evenly.
 *
 * It works on any `table.data-table` without changes to the page: one set of listeners on the
 * document (started once in main.tsx). Widths are set on the table's <col> elements (or on the
 * header cells when there's no <colgroup>) and last until the table is shown again from scratch.
 */

const EDGE = 6; // px from a header cell's right edge that grab the divider
const MIN = 48; // px: no column gets narrower than this

interface Drag {
  sizers: HTMLElement[]; // what carries each column's width: its <col>, or else its header cell
  index: number; // the column left of the divider
  width: number; // the table's, in px
  startX: number;
  left: number; // px
  right: number; // px
}

let drag: Drag | null = null;

/** The header cell whose divider is under the pointer (never the last column's edge). */
function dividerAt(e: PointerEvent | MouseEvent): HTMLTableCellElement | null {
  const th = (e.target as Element | null)?.closest?.("table.data-table > thead > tr > th") as HTMLTableCellElement | null;
  if (!th || !th.nextElementSibling) return null;
  const r = th.getBoundingClientRect();
  return r.right - e.clientX <= EDGE && e.clientX <= r.right + 1 ? th : null;
}

/** Widths are kept as a share of the table, so it still fits when the window or sidebar changes. */
const share = (px: number, width: number) => `${(px / width) * 100}%`;

/** Fix every column at its current width (so only the two beside the divider move): the sizers,
 *  the table's width and each column's width in px. */
function measure(th: HTMLTableCellElement) {
  const table = th.closest("table")!;
  const headers = Array.from(th.parentElement!.children) as HTMLElement[];
  const cols = Array.from(table.querySelectorAll(":scope > colgroup > col")) as HTMLElement[];
  const sizers = cols.length === headers.length ? cols : headers;
  const width = table.getBoundingClientRect().width;
  const px = headers.map((h) => h.getBoundingClientRect().width);
  px.forEach((w, i) => { sizers[i].style.width = share(w, width); });
  return { sizers, width, px };
}

function onPointerDown(e: PointerEvent) {
  if (e.button !== 0) return;
  const th = dividerAt(e);
  if (!th) return;
  e.preventDefault();
  const index = Array.from(th.parentElement!.children).indexOf(th);
  const { sizers, width, px } = measure(th);
  drag = { sizers, index, width, startX: e.clientX, left: px[index], right: px[index + 1] };
  document.body.classList.add("is-resizing-column");
}

function onPointerMove(e: PointerEvent) {
  if (!drag) {
    // Show the resize cursor while over a divider.
    const th = dividerAt(e);
    document.querySelectorAll("th.th--resize-edge").forEach((el) => el !== th && el.classList.remove("th--resize-edge"));
    th?.classList.add("th--resize-edge");
    return;
  }
  const total = drag.left + drag.right;
  const left = Math.min(Math.max(drag.left + e.clientX - drag.startX, MIN), total - MIN);
  drag.sizers[drag.index].style.width = share(left, drag.width);
  drag.sizers[drag.index + 1].style.width = share(total - left, drag.width);
}

function onPointerUp() {
  if (!drag) return;
  drag = null;
  document.body.classList.remove("is-resizing-column");
}

function onDoubleClick(e: MouseEvent) {
  const th = dividerAt(e);
  if (!th) return;
  const index = Array.from(th.parentElement!.children).indexOf(th);
  const { sizers, width, px } = measure(th);
  sizers[index].style.width = sizers[index + 1].style.width = share((px[index] + px[index + 1]) / 2, width);
}

/** A click that ends a drag mustn't also sort the column. */
function onClick(e: MouseEvent) {
  if (dividerAt(e)) e.stopPropagation();
}

let started = false;

export function enableColumnResize() {
  if (started) return;
  started = true;
  document.addEventListener("pointerdown", onPointerDown);
  document.addEventListener("pointermove", onPointerMove);
  document.addEventListener("pointerup", onPointerUp);
  document.addEventListener("pointercancel", onPointerUp);
  document.addEventListener("dblclick", onDoubleClick);
  document.addEventListener("click", onClick, true);
}
