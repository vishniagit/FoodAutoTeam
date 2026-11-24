import type { ReactElement } from "react";
import { tableCopy as t } from "./table-copy";

export function TableCellList({ items }: { items: ReactElement[] }) {
  const [first, ...rest] = items;
  return (
    <div className="table-cell-list">
      {first}
      {rest.length > 0 && (
        <details>
          <summary>{t.more(rest.length)}</summary>
          {rest}
        </details>
      )}
    </div>
  );
}
