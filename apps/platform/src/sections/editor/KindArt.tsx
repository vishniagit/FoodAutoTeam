import type { CardKind } from "./images-copy";

/**
 * E26: schematic example of what each card kind produces (portrait 4:5, like
 * the 1200 × 1500 result). Colours come from tokens via `images.css`.
 */
export default function KindArt({
  kind,
  className = "",
}: {
  kind: CardKind;
  className?: string;
}) {
  return (
    <svg
      className={`kind-art ${className}`}
      viewBox="0 0 120 150"
      aria-hidden="true"
      focusable="false"
      data-kind={kind}
    >
      <rect className="ka-bg" width="120" height="150" rx="8" />
      {kind === "lifestyle" && (
        <>
          <rect className="ka-window" x="12" y="14" width="44" height="52" rx="4" />
          <path className="ka-line" d="M34 14v52M12 40h44" />
          <rect className="ka-table" x="0" y="104" width="120" height="46" />
          <ellipse className="ka-shadow" cx="58" cy="106" rx="24" ry="4" />
          <rect className="ka-cup" x="86" y="86" width="18" height="20" rx="3" />
          <path className="ka-line" d="M104 92c6 0 6 9 0 9" />
          <path className="ka-leaf" d="M18 104c0-14 10-22 18-24-2 10-8 20-18 24z" />
        </>
      )}
      {kind === "hero" && (
        <>
          <circle className="ka-glow" cx="60" cy="70" r="46" />
          <ellipse className="ka-shadow" cx="60" cy="122" rx="30" ry="5" />
          <circle className="ka-dot" cx="22" cy="118" r="5" />
          <circle className="ka-dot" cx="98" cy="116" r="4" />
          <circle className="ka-dot" cx="94" cy="28" r="3" />
        </>
      )}
      {kind === "features" && (
        <ellipse className="ka-shadow" cx="38" cy="124" rx="22" ry="4" />
      )}
      {kind === "hero" && (
        <g>
          <rect className="ka-pack" x="38" y="36" width="44" height="84" rx="8" />
          <rect className="ka-band" x="38" y="62" width="44" height="26" />
          <rect className="ka-label" x="46" y="70" width="28" height="4" rx="2" />
          <rect className="ka-label" x="50" y="78" width="20" height="3" rx="1.5" />
        </g>
      )}
      {kind === "features" && (
        <g>
          <rect className="ka-title" x="12" y="14" width="64" height="8" rx="4" />
          <rect className="ka-subtitle" x="12" y="27" width="40" height="5" rx="2.5" />
          <rect className="ka-pack" x="18" y="48" width="40" height="76" rx="8" />
          <rect className="ka-band" x="18" y="72" width="40" height="22" />
          <rect className="ka-label" x="25" y="79" width="26" height="4" rx="2" />
          {[52, 78, 104].map((y) => (
            <g key={y}>
              <circle className="ka-icon" cx="74" cy={y} r="7" />
              <rect className="ka-text" x="84" y={y - 5} width="26" height="4" rx="2" />
              <rect className="ka-text-soft" x="84" y={y + 2} width="18" height="3" rx="1.5" />
            </g>
          ))}
        </g>
      )}
      {kind === "lifestyle" && (
        <g>
          <rect className="ka-pack" x="42" y="54" width="32" height="52" rx="6" />
          <rect className="ka-band" x="42" y="70" width="32" height="16" />
          <rect className="ka-label" x="48" y="76" width="20" height="3" rx="1.5" />
        </g>
      )}
    </svg>
  );
}
