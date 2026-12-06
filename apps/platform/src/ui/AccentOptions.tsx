import { Check } from "lucide-react";
import { copy3 } from "../i18n/iteration3";
import type { Accent } from "../lib/preferences";
import { displayAccent, safeAccents } from "./safe-accents";

export const accentPaletteTitle = copy3.accent;

export function AccentOptions({
  value,
  onChange,
}: {
  value: string;
  onChange: (accent: Accent) => void;
}) {
  const selected = displayAccent(value);
  return (
    <fieldset className="accent-picker">
      <legend>{copy3.accent}</legend>
      <p className="muted small palette-hint">{copy3.accentHint}</p>
      <div className="accent-options">
        {Object.entries(copy3.accents)
          .filter(([id]) => safeAccents.has(id))
          .map(([id, label]) => (
            <button
              key={id}
              type="button"
              className="accent-option"
              aria-pressed={selected === id}
              onClick={() => onChange(id as Accent)}
            >
              <span className={`accent-swatch swatch-${id}`} aria-hidden="true" />
              <span>{label}</span>
              {selected === id && <Check size={16} aria-hidden="true" />}
            </button>
          ))}
      </div>
    </fieldset>
  );
}
