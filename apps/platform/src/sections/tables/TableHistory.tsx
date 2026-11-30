import { Button } from "../../ui/primitives";
import { Dialog } from "../../ui/overlays";
import { date } from "../../lib/format";
import { t, t21 } from "./copy";
import { display } from "./model";
import { Data, State } from "./shared";
import { useTableContent } from "./useTableContent";

export function renderTableHistory({
  table,
  writable,
  history,
  setHistory,
  cell,
  cellOnly,
  historyQuery,
  undo,
}: Pick<ReturnType<typeof useTableContent>,
  "table" | "writable" | "history" | "setHistory" | "cell" | "cellOnly" | "historyQuery" | "undo"
>) {
  return (
    <Dialog
      open={history}
      onOpenChange={setHistory}
      title={cellOnly ? t.cellHistory : t.history}
      description={cellOnly ? (cell?.column.title ?? t.column) : table.name}
    >
      <State query={historyQuery} />
      <div className="p89-history">
        <Data
          tableId="tables.table-screen.1"
          caption={t.history}
          headings={[
            t.when,
            t.actor,
            t.column,
            t.before,
            t.after,
            ...(writable ? [t21.undo] : []),
          ]}
        >
          {historyQuery.data?.items
            .filter((h) => !cellOnly || h.column_key === cell?.column.key)
            .map((h) => (
              <tr key={h.id}>
                <td>
                  {date(h.created_at.slice(0, 10))}{" "}
                  {h.created_at.slice(11, 19)}
                </td>
                <td>{h.actor}</td>
                <td>
                  {h.column_key === "__row__"
                    ? t21.rowEvent
                    : (table.columns.find((c) => c.key === h.column_key)
                        ?.title ?? h.column_key)}
                </td>
                <td>
                  {display(
                    table.columns.find((c) => c.key === h.column_key) ?? {},
                    h.before?.value,
                  )}
                </td>
                <td>
                  {display(
                    table.columns.find((c) => c.key === h.column_key) ?? {},
                    h.after?.value,
                  )}
                </td>
                {writable && (
                  <td>
                    {h.change_id && (
                      <Button
                        size="compact"
                        onClick={() => void undo(h.change_id!)}
                      >
                        {t21.undo}
                      </Button>
                    )}
                  </td>
                )}
              </tr>
            ))}
        </Data>
      </div>
    </Dialog>
  );
}
