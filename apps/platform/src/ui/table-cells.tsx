import { FIT_KINDS, NUMERIC_KINDS, type ColumnKind } from "./table-meta";

export const cellClasses = (source: string | undefined, kind: string | undefined) =>
  [...new Set([...(source?.split(/\s+/) ?? []), ...(kind?.split(" ") ?? [])])]
    .filter(Boolean)
    .join(" ") || undefined;

/** H18: classes that size and align a column by its kind. */
export const kindClasses = (kind: ColumnKind | "select") =>
  kind === "select"
    ? "selection-cell"
    : [
        `col-${kind}`,
        FIT_KINDS.has(kind) ? "col-fit" : "",
        NUMERIC_KINDS.has(kind) ? "numeric" : "",
      ]
        .filter(Boolean)
        .join(" ");
