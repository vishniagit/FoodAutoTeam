import { Info } from "lucide-react";
import { Tooltip } from "./primitives";
import { periodCopy as t } from "./period-copy";
import "./revenue-basis.css";
export default function RevenueBasis({
  basis,
}: {
  basis: "accrual" | "operational";
}) {
  return (
    <Tooltip text={t[basis]}>
      <button
        type="button"
        className="revenue-basis muted"
        aria-label={`${t.basis}: ${t[basis]}`}
      >
        <Info size={14} aria-hidden="true" />
      </button>
    </Tooltip>
  );
}
