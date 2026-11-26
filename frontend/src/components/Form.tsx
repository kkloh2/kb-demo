import { createContext, useContext, useState, type FormEvent, type ReactNode } from "react";
import { AlertIcon } from "./Icons";

/**
 * A form that checks its fields itself (see ALERTS in tokens.css): the browser's own validation
 * bubbles are turned off, and each field that needs fixing shows a message under it (<FieldError
 * name=…/>). Messages appear on submit and clear as soon as that field is edited. `onSubmit` only
 * runs when every field is valid. Fields are checked with their usual attributes (required,
 * type="email" / "url", min, max) and found by their `name`.
 */
const Errors = createContext<Record<string, string>>({});

type Field = HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement;

export function Form({
  onSubmit,
  children,
  className,
}: {
  onSubmit: (e: FormEvent<HTMLFormElement>) => void;
  children: ReactNode;
  className?: string;
}) {
  const [errors, setErrors] = useState<Record<string, string>>({});

  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const found: Record<string, string> = {};
    let first: Field | null = null;
    for (const el of Array.from(e.currentTarget.elements)) {
      if (!(el instanceof HTMLInputElement || el instanceof HTMLSelectElement || el instanceof HTMLTextAreaElement)) continue;
      if (!el.name || !el.willValidate || el.checkValidity()) continue;
      found[el.name] = messageFor(el);
      first ??= el;
    }
    setErrors(found);
    if (first) {
      first.focus();
      return;
    }
    onSubmit(e);
  }

  function edited(e: FormEvent<HTMLFormElement>) {
    const name = (e.target as Field).name;
    if (name && errors[name]) {
      setErrors((all) => {
        const rest = { ...all };
        delete rest[name];
        return rest;
      });
    }
  }

  return (
    <form noValidate className={className} onSubmit={submit} onInput={edited} onChange={edited}>
      <Errors.Provider value={errors}>{children}</Errors.Provider>
    </form>
  );
}

/** The message for one field, under it. Renders nothing while the field is fine. */
export function FieldError({ name }: { name: string }) {
  const message = useContext(Errors)[name];
  return message ? (
    <span className="field-error" role="alert">
      <AlertIcon />
      {message}
    </span>
  ) : null;
}

function messageFor(el: Field): string {
  const label = el.closest(".form-field")?.querySelector(":scope > span")?.textContent?.trim() || "This field";
  const v = el.validity;
  if (v.valueMissing) return `${label} is required.`;
  if (v.typeMismatch && el.type === "url") return "Enter a full link, starting with https://.";
  if (v.typeMismatch && el.type === "email") return "Enter a valid email address.";
  if (v.badInput) return "Enter a number.";
  if ((v.rangeUnderflow || v.rangeOverflow) && el instanceof HTMLInputElement) return `Enter a number from ${el.min} to ${el.max}.`;
  if (v.tooLong && "maxLength" in el) return `Use at most ${el.maxLength} characters.`;
  return el.validationMessage;
}
