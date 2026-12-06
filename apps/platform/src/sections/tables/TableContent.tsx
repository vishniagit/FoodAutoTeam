import { responseEvidence } from "../../ui/BlockMenu-model";
import { downloadBlockWorkbook } from "../../ui/BlockMenu-export";
import { useRef, useState } from "react";
import { BlockMenu } from "../../ui/BlockMenu";
import { api } from "../../api/client";
import type { Me } from "../../shell/model";
import { Button, Card, Toolbar } from "../../ui/primitives";
import { Dialog } from "../../ui/overlays";
import { t } from "./copy";
import { BulkBar, BulkConfirm } from "../../ui/BulkBar";
import { p24 } from "../../i18n/p24";
import { canDelete, display, tableKey, type Detail } from "./model";
import { Failure, response, State } from "./shared";
import ColumnDialog from "./ColumnDialog";
import AIReview from "./AIReview";
import SourceBar from "./SourceBar";
import CoachMarks from "./CoachMarks";
import { useWorkspace } from "./useWorkspace";
import { useTableContent } from "./useTableContent";
import { renderTableToolbar } from "./TableToolbar";
import { TableAiTools, TableAiConfirmation } from "./TableAiTools";
import { renderTableFilters } from "./TableFilters";
import { renderTableData } from "./TableData";
import { renderTableHistory } from "./TableHistory";
import { TableSettings } from "./TableSettings";
import { DeleteTablesDialog } from "./DeleteTablesDialog";

export function Content({
  table,
  me,
  workspace,
  onDeleted,
}: {
  table: Detail;
  me: Me;
  workspace: ReturnType<typeof useWorkspace>;
  onDeleted: () => void;
}) {
  const [deleting, setDeleting] = useState<Detail>();
  const actionsTrigger = useRef<HTMLButtonElement>(null);
  const screenState = useTableContent({ table, me, workspace });
  const {
    id, writable, client, action, viewsWritable, savedView, screen, setScreen, template,
    viewId, extra, setExtra, column, setColumn, selected, setSelected,
    deciding, removeOpen, setRemoveOpen, mobileTools, setMobileTools, setHistory, cell,
    setCellOnly, settings, setSettings, saving, writeError, rowsQuery, rows,
    runItems, columns, aiColumns, chooseView, decide, viewControls,
    layoutTools,
  } = screenState;
  return (
    <BlockMenu
      title={table.name}
      kind="table"
      evidence={responseEvidence({ columns })}
      download={() => downloadBlockWorkbook(id, table.name)}
      copyTable={() =>
        [
          columns.map((column) => column.title).join("\t"),
          ...rows.map((row) =>
            columns
              .map((column) =>
                display(column, row.cells[column.key]).replace(
                  /[\t\r\n]+/g,
                  " ",
                ),
              )
              .join("\t"),
          ),
        ].join("\n")
      }
    >
      <div ref={setScreen}>
        {renderTableToolbar({
          ...screenState,
          actionsTrigger,
          deleteTable: canDelete(table, me) ? () => setDeleting(table) : undefined,
        })}
        {!workspace.narrow && layoutTools}
        <SourceBar table={table} writable={writable} />
        {writable && template && aiColumns.length > 0 && <CoachMarks root={screen} />}
        <TableAiTools {...screenState} />
        {mobileTools && (
          <Dialog
            open
            onOpenChange={setMobileTools}
            title={t.adapt}
            description={t.autoSaveHint}
          >
            <div className="stack p26-layout-dialog">
              {viewControls}
              {layoutTools}
            </div>
          </Dialog>
        )}
        {renderTableFilters(screenState)}
        <div className="row-between">
          <span className="muted small">
            {t.loaded}: {rows.length} · {t.selected}: {selected.length}
          </span>
          <span role="status">
            {saving || savedView.state === "saving"
              ? t.saving
              : writeError ||
                (savedView.state === "error"
                  ? t.saveFailed
                  : viewsWritable
                    ? t.saved
                    : t.localView)}
          </span>
        </div>
        {savedView.state === "error" && (
          <Button onClick={() => chooseView(viewId)}>{t.reloadView}</Button>
        )}
        <State query={rowsQuery} />
        {rowsQuery.error instanceof Failure &&
          rowsQuery.error.status === 409 && (
            <Button
              onClick={() =>
                void client.resetQueries({
                  queryKey: [...tableKey, id, "rows"],
                })
              }
            >
              {t.retry}
            </Button>
          )}
        {renderTableData(screenState)}
        {writable && (
          <BulkBar count={selected.length} clear={() => setSelected([])}>
            <Button
              variant="danger"
              disabled={action.busy}
              onClick={() => setRemoveOpen(true)}
            >
              {t.deleteRows}
            </Button>
          </BulkBar>
        )}
        <BulkConfirm
          open={removeOpen}
          close={() => setRemoveOpen(false)}
          label={t.deleteRows}
          fields={<p>{p24.irreversible}</p>}
          items={rows.filter((row) => selected.includes(row.id))}
          run={(row) =>
            response(
              api.DELETE("/v3/tables/{identity}/rows/{row_id}", {
                params: { path: { identity: id, row_id: row.id } },
                body: { version: row.version },
              }),
            )
          }
          done={async (outcome) => {
            setSelected(outcome.failed.map((r) => r.id));
            await client.invalidateQueries({ queryKey: [...tableKey, id] });
          }}
        />
        <TableAiConfirmation {...screenState} />
        {aiColumns.length > 0 && (
          <AIReview
            columns={table.columns}
            runs={runItems}
            rows={rows}
            writable={writable}
            busy={deciding}
            decide={decide}
            narrow={workspace.narrow}
          />
        )}
        <details
          className="p26-extra"
          onToggle={(e) => setExtra(e.currentTarget.open)}
        >
          <summary>{t.extra}</summary>
          {extra && (
            <>
              <Toolbar>
                {writable && (
                  <>
                    <Button onClick={() => setColumn(null)}>
                      {t.addColumn}
                    </Button>
                  </>
                )}
                <Button
                  disabled={!cell}
                  onClick={() => {
                    setCellOnly(true);
                    setHistory(true);
                  }}
                >
                  {t.cellHistory}
                </Button>
              </Toolbar>
              {writable && (
                <details>
                  <summary>{t.columns}</summary>
                  <div className="p89-column-list">
                    {table.columns.map((c) => (
                      <Button
                        key={c.id}
                        size="compact"
                        onClick={() => setColumn(c)}
                      >
                        {c.title}
                        {c.hidden ? ` · ${t.hidden}` : ""}
                      </Button>
                    ))}
                  </div>
                </details>
              )}
              {table.binding?.target === "product_costs" && (
                <Card title={t.binding}>
                  <p>{t.bindingHint}</p>
                  <Button asChild>
                    <a href="/finance?tab=costs">{t.finance}</a>
                  </Button>
                </Card>
              )}
            </>
          )}
        </details>
        {column !== undefined && (
          <ColumnDialog
            table={table}
            column={column ?? undefined}
            close={() => setColumn(undefined)}
          />
        )}
        {renderTableHistory(screenState)}
        {settings && (
          <TableSettings
            table={table}
            me={me}
            close={() => setSettings(false)}
          />
        )}
        <DeleteTablesDialog
          tables={deleting ? [deleting] : []}
          returnFocus={actionsTrigger}
          close={() => setDeleting(undefined)}
          onDeleted={(ids) => { if (ids.length) onDeleted(); }}
        />
      </div>
    </BlockMenu>
  );
}
