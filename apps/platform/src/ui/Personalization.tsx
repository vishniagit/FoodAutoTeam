import { safeAccents } from "./safe-accents";
import { Rows2, Rows3, Rows4 } from "lucide-react";
import { copy3 } from "../i18n/iteration3";
import { useLab } from "../lab/context";
import type { Accent, Density } from "../lib/preferences";
const densities = { compact: Rows4, comfort: Rows3, spacious: Rows2 };
export function DensityPicker() {
  const { density, preference } = useLab();
  return (
    <div className="density-picker" role="group" aria-label={copy3.density}>
      {Object.entries(densities).map(([id, Icon]) => (
        <button
          key={id}
          type="button"
          aria-label={copy3.densities[id as Density]}
          title={copy3.densities[id as Density]}
          aria-pressed={density === id}
          onClick={() => preference({ density: id as Density })}
        >
          <Icon aria-hidden="true" />
        </button>
      ))}
    </div>
  );
}
export function AccentPicker() {
  const { accent, preference } = useLab();
  return (
    <fieldset className="accent-picker">
      <legend>{copy3.accent}</legend>
      <div className="accent-options">
        {Object.entries(copy3.accents).filter(([id]) => safeAccents.has(id)).map(([id, label]) => (
          <button
            type="button"
            className="accent-option"
            key={id}
            aria-pressed={accent === id}
            onClick={() => preference({ accent: id as Accent })}
          >
            <span className={`accent-swatch swatch-${id}`} aria-hidden="true" />
            <span>{label}</span>
          </button>
        ))}
      </div>
    </fieldset>
  );
}
export function DirectionPicker() {
  const { direction, preference } = useLab();
  return (
    <div className="direction-picker" role="group" aria-label={copy3.direction}>
      {(["a", "b"] as const).map((id) => (
        <button
          key={id}
          type="button"
          aria-pressed={direction === id}
          title={copy3.directions[id]}
          aria-label={copy3.directions[id]}
          onClick={() => preference({ direction: id })}
        >
          {id.toUpperCase()}
        </button>
      ))}
    </div>
  );
}
