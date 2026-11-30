import { ExplainValue } from "../../explain/ExplainValue";
import { AttentionLabel } from "../../explain/AttentionLabel";
import { AttentionFilter } from "../../explain/AttentionFilter";
import { Suspense } from "react";
import { Button, Select, Skeleton, EmptyState } from "../../ui/primitives";
import { Kanban } from "../../ui/data";
import { t } from "./copy";
import { display, photoUrl } from "./model";
import RowCards from "./RowCards";
import { TableChart, Grid } from "./TableScreen";
import { useTableContent } from "./useTableContent";

export function renderTableData({
  table,
  workspace,
  id,
  writable,
  savedView,
  draft,
  layout,
  kind,
  group,
  photo,
  autoSize,
  selected,
  setSelected,
  setRemoveOpen,
  setCell,
  loadTarget,
  onlyAttention,
  setOnlyAttention,
  rowsQuery,
  rows,
  showExplain,
  aggregateRequest,
  runItems,
  pendingCells,
  columns,
  summary,
  entries,
  toggleGroup,
  loadMore,
  write,
  resize,
}: Pick<ReturnType<typeof useTableContent>,
  "table" | "workspace" | "id" | "writable" | "savedView" | "draft" | "layout" | "kind" | "group" | "photo" | "autoSize" | "selected" | "setSelected" | "setRemoveOpen" | "setCell" | "loadTarget" | "onlyAttention" | "setOnlyAttention" | "rowsQuery" | "rows" | "showExplain" | "aggregateRequest" | "runItems" | "pendingCells" | "columns" | "summary" | "entries" | "toggleGroup" | "loadMore" | "write" | "resize"
>) {
  return (
    <div
      className="p26-viewport"
      data-testid="table-viewport"
      data-coach="data"
      data-kind={kind === "grid" && !(workspace.narrow && layout.narrow_kind !== "grid") ? "grid" : "other"}
      data-group-count={group ? (summary.data?.groups?.length ?? 0) : 0}
    >
      {summary.error && <p role="alert">{t.summaryUnavailable}</p>}
      <AttentionFilter count={rowsQuery.data?.pages[0]?.attention_total} only={onlyAttention}
        onChange={(only) => {
          loadTarget.current = 0;
          setSelected([]);
          setOnlyAttention(only);
        }} />
      {kind === "chart" ? (
        <Suspense fallback={<Skeleton rows={5} />}>
          <TableChart
            id={id}
            name={table.name}
            columns={columns}
            rows={rows}
            partial={!!rowsQuery.hasNextPage}
          />
        </Suspense>
      ) : columns.length === 0 ? (
        <EmptyState reason={t.noColumns} />
      ) : kind === "grid" &&
        workspace.narrow &&
        layout.narrow_kind !== "grid" ? (
        <RowCards
          entries={entries}
          columns={columns}
          list={layout.narrow_kind === "list"}
          writable={writable}
          write={write}
          more={rowsQuery.hasNextPage}
          loadMore={loadMore}
          toggleGroup={toggleGroup}
          collapsed={layout.collapsed_groups}
          select={setSelected}
          selected={selected}
          pending={pendingCells}
          explainGroup={(key) => aggregateRequest("count", undefined, key)}
        />
      ) : kind === "grid" ? (
        <Suspense fallback={<Skeleton rows={6} />}>
          <Grid
            columns={columns}
            rows={rows}
            entries={entries}
            layout={layout}
            summary={summary.data}
            explainAggregate={(column, key) => {
              const operation = layout.summary === "none" ? "sum" : layout.summary;
              showExplain?.(aggregateRequest(column ? operation : "count", column, key));
            }}
            toggleGroup={toggleGroup}
            autoSize={autoSize}
            widths={(column_widths) =>
              savedView.update({
                column_widths: { ...draft.column_widths, ...column_widths },
              })
            }
            reorder={(column_order) =>
              savedView.updateLayout({ column_order })
            }
            writable={writable}
            write={write}
            more={rowsQuery.hasNextPage}
            loadMore={loadMore}
            selection={selected}
            setSelection={setSelected}
            inspect={(row, column) => setCell({ row, column })}
            resize={resize}
            runs={runItems}
            name={table.name}
            fill={workspace.fullscreen}
            remove={
              writable
                ? (row) => {
                    setSelected([row.id]);
                    setRemoveOpen(true);
                  }
                : undefined
            }
          />
        </Suspense>
      ) : kind === "kanban" ? (
        table.columns.find((c) => c.key === group)?.type !== "select" ? (
          <EmptyState reason={t.kanbanHint} />
        ) : (
          <Kanban
            items={rows}
            columns={[
              ...new Set([
                ...((table.columns.find((c) => c.key === group)?.config
                  ?.choices as string[] | undefined) ?? []),
                t.noValue,
              ]),
            ]}
            groupBy={(r) => String(r.cells[group] ?? t.noValue)}
            count={(name, count) => {
              const key = JSON.stringify(name === t.noValue ? null : name);
              const totals = summary.data?.groups?.find((item) => item.key === key);
              return <ExplainValue request={totals?.count ? aggregateRequest("count", undefined, key) : undefined} attention={totals?.attention}>
                {totals?.count ?? count}
              </ExplainValue>;
            }}
            render={(r) => (
              <>
                <strong>
                  {columns[0]
                    ? display(columns[0], r.cells[columns[0].key])
                    : t.empty}
                </strong>
                <AttentionLabel signal={r.attention} compact />
                {writable && (
                  <Select
                    label={t.group}
                    value={String(r.cells[group] ?? "empty")}
                    options={[
                      { value: "empty", label: t.noValue },
                      ...(
                        (table.columns.find((c) => c.key === group)?.config
                          ?.choices as string[] | undefined) ?? []
                      ).map((value) => ({ value, label: value })),
                    ]}
                    onChange={(value) =>
                      write([
                        {
                          row_id: r.id,
                          key: group,
                          value: value === "empty" ? null : value,
                        },
                      ])
                    }
                  />
                )}
              </>
            )}
          />
        )
      ) : (
        <div className="p89-cards" role="region" aria-label={t.gallery} tabIndex={0}>
          {rows.map((row) => (
            <article className="product-tile" key={row.id}>
              <AttentionLabel signal={row.attention} />
              {photo && photoUrl(row.cells[photo]) ? (
                <img
                  className="p89-photo"
                  src={photoUrl(row.cells[photo])!}
                  referrerPolicy="no-referrer"
                  alt=""
                  loading="lazy"
                />
              ) : (
                <span className="muted">{t.noPhoto}</span>
              )}
              {columns.slice(0, 4).map((col) => (
                <p key={col.key}>
                  <strong>{col.title}: </strong>
                  {display(col, row.cells[col.key])}
                </p>
              ))}
            </article>
          ))}
        </div>
      )}
      {!rows.length && !rowsQuery.isPending && (
        <EmptyState
          reason={rowsQuery.data?.pages[0]?.reason ?? t.emptyReason}
        />
      )}
      {rowsQuery.hasNextPage && (
        <Button disabled={rowsQuery.isFetching} onClick={loadMore}>
          {t.more}
        </Button>
      )}
      {summary.data && kind !== "chart" && (
        <div className="p26-mobile-summary">
          <span>{t.allRows} <ExplainValue request={aggregateRequest("count")} attention={summary.data.attention}>
            {summary.data.count}
          </ExplainValue></span>
          {layout.summary !== "none" && columns.map((column) => {
            const totals = summary.data?.columns[column.key];
            const operation = layout.summary;
            return totals && operation !== "none" && (
              <span key={column.key}>{column.title}{" "}
                <ExplainValue request={totals.count ? aggregateRequest(operation, column.key) : undefined}>
                  {operation === "count" ? totals.count : display(column, totals[operation])}
                </ExplainValue>
              </span>
            );
          })}
        </div>
      )}
    </div>
  );
}
