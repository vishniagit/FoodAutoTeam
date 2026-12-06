import { useRef, useState, type RefObject } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api } from "../../api/client";
import { runBulk, type BulkResult } from "../../ui/BulkBar";
import { Dialog } from "../../ui/overlays";
import { Button } from "../../ui/primitives";
import { t } from "./copy";
import { tableKey, tableListKey, type Table } from "./model";
import { response } from "./shared";

export function DeleteTablesDialog({
  tables,
  close,
  onDeleted,
  returnFocus,
}: {
  tables: Table[];
  close: () => void;
  onDeleted: (ids: string[]) => void;
  returnFocus?: RefObject<HTMLElement | null>;
}) {
  const client = useQueryClient();
  const running = useRef(false);
  const [progress, setProgress] = useState<number>();
  const [outcome, setOutcome] = useState<BulkResult>();
  const busy = progress !== undefined;
  const single = tables.length === 1;

  function dismiss() {
    setOutcome(undefined);
    close();
  }

  async function confirm() {
    if (running.current || !tables.length || outcome) return;
    running.current = true;
    setProgress(0);
    try {
      const result = await runBulk(
        tables,
        (table) => response(api.DELETE("/v3/tables/{identity}", {
          params: { path: { identity: table.id } },
          body: { version: table.version },
        })),
        setProgress,
      );
      if (result.ok.length) {
        const deleted = new Set(result.ok);
        client.setQueryData<{ items: Table[] }>(tableListKey, (list) =>
          list && { ...list, items: list.items.filter((table) => !deleted.has(table.id)) },
        );
        toast.success(t.deletedTables(result.ok.length));
      }
      if (result.failed.length) setOutcome(result);
      else dismiss();
      onDeleted(result.ok);
      void client.invalidateQueries({ queryKey: tableKey });
    } finally {
      running.current = false;
      setProgress(undefined);
    }
  }

  return (
    <Dialog
      open={tables.length > 0}
      returnFocus={returnFocus}
      onOpenChange={(open) => {
        if (!open && !running.current) dismiss();
      }}
      title={single ? t.deleteTableQuestion(tables[0].name) : t.deleteSelectedQuestion(tables.length)}
      description={single ? t.deleteDescription : t.deleteSelectedDescription}
    >
      {busy && <p role="status">{t.deleteProgress(progress, tables.length)}</p>}
      {outcome && (
        <div className="p89-delete-result" role="status">
          <strong>{t.deletedTables(outcome.ok.length)}</strong>
          <p>{t.deleteFailed}</p>
          <ul>
            {outcome.failed.map(({ id, reason }) => (
              <li key={id}>{tables.find((table) => table.id === id)?.name}: {reason}</li>
            ))}
          </ul>
        </div>
      )}
      <div className="dialog-actions p89-delete-actions">
        <Button type="button" disabled={busy} onClick={dismiss}>
          {outcome ? t.close : t.cancel}
        </Button>
        {!outcome && (
          <Button type="button" variant="danger" disabled={busy} onClick={() => void confirm()}>
            {t.remove}
          </Button>
        )}
      </div>
    </Dialog>
  );
}
