import { useId, useRef, useState, type ReactNode } from "react";
import { ApiError } from "../shell/model";
import { p24 as t } from "../i18n/p24";
import { Button } from "./primitives";
import "./interaction.css";
export function InlineEdit({
  value,
  label,
  save,
  refresh,
  options,
  type = "text",
  disabled = false,
  children,
  required = false,
  maxLength = 500,
  action,
}: {
  value: string;
  label: string;
  save: (value: string) => Promise<unknown>;
  refresh?: () => unknown;
  options?: { value: string; label: string }[];
  type?: "text" | "date" | "number";
  disabled?: boolean;
  children?: ReactNode;
  required?: boolean;
  maxLength?: number;
  action?: string;
}) {
  const [editing, setEditing] = useState(false),
    [draft, setDraft] = useState(value),
    [optimistic, setOptimistic] = useState<string>(),
    [error, setError] = useState("");
  const [busy, setBusy] = useState(false),
    guard = useRef(false),
    display = useRef<HTMLButtonElement>(null),
    errorId = useId();
  const labelId = useId(),
    valueId = useId();
  const shown = optimistic ?? value;
  function begin() {
    if (disabled || busy) return;
    setDraft(shown);
    setError("");
    setEditing(true);
  }
  function close() {
    setEditing(false);
    requestAnimationFrame(() => display.current?.focus());
  }
  async function commit() {
    if (guard.current || (required && !draft.trim())) return;
    if (draft === value) {
      close();
      return;
    }
    guard.current = true;
    setBusy(true);
    setError("");
    setOptimistic(draft);
    close();
    try {
      await save(draft);
      setOptimistic(undefined);
    } catch (e) {
      setOptimistic(undefined);
      setError(
        e instanceof ApiError && e.status === 409 ? t.conflict : t.failed,
      );
      await refresh?.();
    } finally {
      guard.current = false;
      setBusy(false);
    }
  }
  return (
    <span className="p24-inline" aria-busy={busy}>
      {editing ? (
        <span
          className="p24-inline-form"
          onKeyDown={(e) => {
            if (e.key === "Escape") {
              e.stopPropagation();
              e.preventDefault();
              close();
            }
            if (e.key === "Enter" && !e.nativeEvent.isComposing) {
              e.stopPropagation();
              e.preventDefault();
              void commit();
            }
          }}
        >
          {options ? (
            <select
              autoFocus
              aria-label={label}
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
            >
              {options.map((o) => (
                <option key={o.value} value={o.value}>
                  {o.label}
                </option>
              ))}
            </select>
          ) : (
            <input
              autoFocus
              aria-label={label}
              type={type}
              step={type === "number" ? "any" : undefined}
              value={draft}
              maxLength={maxLength}
              required={required}
              onChange={(e) => setDraft(e.target.value)}
            />
          )}
          <Button type="button" size="compact" onClick={() => void commit()}>
            {t.save}
          </Button>
          <Button type="button" size="compact" onClick={close}>
            {t.cancel}
          </Button>
        </span>
      ) : (
        <button
          ref={display}
          data-action={action}
          type="button"
          className="p24-inline-value"
          aria-labelledby={`${labelId} ${valueId}`}
          aria-describedby={error ? errorId : undefined}
          disabled={disabled || busy}
          onClick={(e) => {
            if (!e.detail) begin();
          }}
          onDoubleClick={begin}
          onKeyDown={(e) => {
            if (e.key === "Enter") {
              e.preventDefault();
              e.stopPropagation();
              begin();
            }
          }}
          title={label}
        >
          <span id={labelId} className="sr-only">
            {t.edit}: {label}
          </span>
          {busy ? (
            <span
              className="p24-spinner"
              role="status"
              aria-label={t.working}
            />
          ) : null}
          <span id={valueId}>
            {optimistic !== undefined
              ? (options?.find((o) => o.value === shown)?.label ?? shown)
              : (children ??
                options?.find((o) => o.value === shown)?.label ??
                (shown || t.empty))}
          </span>
        </button>
      )}
      {error && (
        <small role="alert" id={errorId}>
          {error}
        </small>
      )}
    </span>
  );
}
