import { AccentOptions } from "./AccentOptions";
import { Rows2, Rows3, Rows4 } from "lucide-react";
import { copy3 } from "../i18n/iteration3";
import { useLab } from "../lab/context";
import type { Density } from "../lib/preferences";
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
  return <AccentOptions value={accent} onChange={(next) => preference({ accent: next })} />;
}
