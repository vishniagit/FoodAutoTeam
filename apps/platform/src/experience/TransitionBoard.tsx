import { useState, type ReactNode } from "react";
import { Badge, Button, Select } from "../ui/primitives";
import { ChevronDown } from "lucide-react";
import { Menu } from "../ui/overlays";
import { p23 as t } from "../i18n/p23";
/** A drop proposes an existing domain action. The caller still opens its confirmation form. */
export function TransitionBoard<T>({
  columns,
  className = "",
  columnClassName = "",
  items,
  id,
  status,
  title,
  render,
  move,
  movement,
}: {
  columns: { value: string; label: string; count?: number }[];
  className?: string;
  columnClassName?: string;
  items: T[];
  id: (item: T) => string;
  status: (item: T) => string;
  title: (item: T) => string;
  render: (item: T) => ReactNode;
  move: (item: T, target: string) => Promise<string | null>;
  movement?: { label: string; hint: string; targets: (item: T) => string[] };
}) {
  const [drag, setDrag] = useState<T | null>(null),
    [message, announce] = useState(""),
    [busy, setBusy] = useState(false);
  const propose = async (item: T, target: string) => {
    if (busy || status(item) === target) return;
    setBusy(true);
    try {
      announce(
        (await move(item, target)) ??
          t.proposed(
            title(item),
            columns.find((c) => c.value === target)?.label ?? target,
          ),
      );
    } catch {
      announce(t.unavailable);
    } finally {
      setBusy(false);
      setDrag(null);
    }
  };
  return (
    <>
      <p className="small muted">{movement?.hint ?? t.dropHint}</p>
      <p role="status" aria-live="polite">
        {message}
      </p>
      <div className={`kanban ${className}`} aria-busy={busy}>
        {columns.map((column) => (
          <section
            key={column.value}
            className={`kanban-column ${columnClassName}`}
            aria-label={column.label}
            onDragOver={(e) => {
              if (drag) e.preventDefault();
            }}
            onDrop={(e) => {
              e.preventDefault();
              if (drag) void propose(drag, column.value);
            }}
          >
            <h3>
              {column.label}
              {column.count !== undefined && (
                <>
                  {" "}
                  <Badge>{column.count}</Badge>
                </>
              )}
            </h3>
            {items
              .filter((item) => status(item) === column.value)
              .map((item) => {
                const candidates = movement?.targets(item);
                const targets = candidates ? columns.filter(column => candidates.includes(column.value)) : columns;
                return (
                  <article
                    className="kanban-item"
                    key={id(item)}
                    draggable={!busy && targets.length > 0}
                    onDragStart={(event) => {
                      setDrag(item);
                      event.dataTransfer.setData("application/slimteam-card", id(item));
                    }}
                    onDragEnd={() => setDrag(null)}
                  >
                    {render(item)}
                    {movement ? (
                      targets.length > 0 && (
                        <Menu
                          trigger={<Button size="compact" disabled={busy} icon={<ChevronDown size={14} />}
                            aria-label={`${movement.label}: ${title(item)}`}>{movement.label}</Button>}
                          items={targets.map(column => ({ label: column.label, action: () => void propose(item, column.value) }))}
                        />
                      )
                    ) : (
                      <fieldset disabled={busy}>
                        <Select label={`${t.move}: ${title(item)}`} value={status(item)} options={columns}
                          onChange={(target) => void propose(item, target)} />
                      </fieldset>
                    )}
                  </article>
                );
              })}
            {drag && (
              <Button
                disabled={busy}
                onClick={() => void propose(drag, column.value)}
              >
                {t.move}
              </Button>
            )}
          </section>
        ))}
      </div>
    </>
  );
}
