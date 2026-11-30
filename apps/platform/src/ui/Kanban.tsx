import { msg } from "../i18n/ru";
import { type ReactNode } from "react";
import { Badge, Button } from "./primitives";

export function Kanban<T>({
  items,
  columns,
  groupBy,
  render,
  onMove,
  count,
}: {
  items: T[];
  columns: string[];
  groupBy: (item: T) => string;
  render: (item: T) => ReactNode;
  count?: (column: string, loaded: number) => ReactNode;
  onMove?: (item: T, column: string) => void;
}) {
  return (
    <div className="kanban">
      {columns.map((col) => (
        <section key={col} className="kanban-column">
          <div className="row-between">
            <h3>{col}</h3>
            {count ? count(col, items.filter((i) => groupBy(i) === col).length)
              : <Badge>{items.filter((i) => groupBy(i) === col).length}</Badge>}
          </div>
          {items
            .filter((i) => groupBy(i) === col)
            .map((item, index) => (
              <div key={index} className="kanban-item">
                {render(item)}
                {onMove && (
                  <Button
                    variant="ghost"
                    onClick={() =>
                      onMove(
                        item,
                        columns[(columns.indexOf(col) + 1) % columns.length],
                      )
                    }
                  >
                    {msg("sleduyuschii_status")}
                  </Button>
                )}
              </div>
            ))}
        </section>
      ))}
    </div>
  );
}
