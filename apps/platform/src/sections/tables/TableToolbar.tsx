import { downloadBlockWorkbook } from "../../ui/BlockMenu-export";
import { MoreHorizontal } from "lucide-react";
import type { Ref } from "react";
import { api } from "../../api/client";
import { Button, Badge } from "../../ui/primitives";
import { Menu } from "../../ui/overlays";
import { t } from "./copy";
import { response } from "./shared";
import { useTableContent } from "./useTableContent";

export function renderTableToolbar({
  table,
  workspace,
  id,
  writable,
  action,
  setColumn,
  setMobileTools,
  setHistory,
  setCellOnly,
  setSettings,
  viewControls,
  deleteTable,
  actionsTrigger,
}: Pick<ReturnType<typeof useTableContent>,
  "table" | "workspace" | "id" | "writable" | "action" | "setColumn" | "setMobileTools" | "setHistory" | "setCellOnly" | "setSettings" | "viewControls"
> & { deleteTable?: () => void; actionsTrigger: Ref<HTMLButtonElement> }) {
  return (
    <div className="toolbar p1089-table-toolbar">
      {!workspace.narrow && viewControls}
      <span className="grow" />
      {!writable && <Badge>{t.readonly}</Badge>}
      {writable && (
        <Button onClick={() => setColumn(null)}>{t.addColumn}</Button>
      )}
      {writable && (
        <Button
          variant="primary"
          disabled={action.busy}
          onClick={() =>
            void action.run(() =>
              response(
                api.POST("/v3/tables/{identity}/rows", {
                  params: { path: { identity: id } },
                  body: { rows: [{ cells: {} }] },
                }),
              ),
            )
          }
        >
          {t.addRow}
        </Button>
      )}
      <Menu
        trigger={
          <Button ref={actionsTrigger}>
            <MoreHorizontal size={16} />
            {t.actions}
          </Button>
        }
        items={[
          ...(workspace.narrow
            ? [
                {
                  label: t.adapt,
                  action: () =>
                    requestAnimationFrame(() => setMobileTools(true)),
                },
              ]
            : []),
          {
            label: t.rename,
            action: () => requestAnimationFrame(() => setSettings(true)),
          },
          {
            label: t.history,
            action: () =>
              requestAnimationFrame(() => {
                setCellOnly(false);
                setHistory(true);
              }),
          },
          {
            label: t.finance,
            action: () => {
              location.href = "/finance?tab=costs";
            },
          },
          {
            label: t.export,
            action: () =>
              void action.run(() => downloadBlockWorkbook(id, table.name)),
          },
          ...(deleteTable
            ? [{
                label: t.deleteTable,
                danger: true,
                action: () => requestAnimationFrame(deleteTable),
              }]
            : []),
        ]}
      />
    </div>
  );
}
