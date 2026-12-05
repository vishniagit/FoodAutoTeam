import { ExplainValue } from "../../explain/ExplainValue";
import { countRequest } from "../../explain/operational";
import { AttentionFilter } from "../../explain/AttentionFilter";
import { decisionResult } from "./decision-result";
import { confirmLabel, decisionAmounts, decisionName } from "./decision-preview";
import { f3 } from "./f3-copy";
import { useState } from "react";
import { useInfiniteQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api } from "../../api/client";
import { DataTable } from "../../ui/data";
import { usePhoneLayout } from "../../ui/usePhoneLayout";
import type { ColumnDef } from "@tanstack/react-table";
import {
  ContextMenu,
  ContextMenuButton,
  objectActions,
} from "../../ui/ContextMenu";
import { result, type SearchItem } from "../../shell/model";
import { Button, Card, Checkbox, EmptyState, Input, Select, Toolbar } from "../../ui/primitives";
import { DateValue, State, Table } from "../../ui/Operations";
import { t } from "./copy";
import { canConfirm, origin, queryKey, selectedActions, type Kind, type Provider, type Rule, type Status } from "./model";
import { ActionInspector, SignalTasks } from "./ActionInspector";

export function Decisions({
  liveWrites,
  journal,
  rules,
  canDecide,
  canRead,
  select,
}: {
  liveWrites?: boolean;
  journal: boolean;
  rules: Rule[];
  canDecide: boolean;
  canRead: boolean;
  select: (item: SearchItem) => void;
}) {
  const [provider, setProvider] = useState("all"),
    [kind, setKind] = useState("all"),
    [rule, setRule] = useState("all");
  const [status, setStatus] = useState(journal ? "all" : "draft");
  const filters = {
    provider: provider === "all" ? undefined : (provider as Provider),
    kind: kind === "all" ? undefined : kind,
    rule_id: rule === "all" ? undefined : rule,
    status: status === "all" ? undefined : (status as Status),
  };
  return (
    <>
      {canRead && (
        <>
          <Toolbar>
            <Select
              label={t.provider}
              value={provider}
              onChange={setProvider}
              options={[
                { value: "all", label: t.allProviders },
                ...Object.entries(t.providers).map(([value, label]) => ({
                  value,
                  label,
                })),
              ]}
            />
            <Select
              label={t.kind}
              value={kind}
              onChange={setKind}
              options={[
                { value: "all", label: t.allKinds },
                ...Object.entries(t.kinds).map(([value, label]) => ({
                  value,
                  label,
                })),
              ]}
            />
            <Select
              label={t.ruleFilter}
              value={rule}
              onChange={setRule}
              options={[
                { value: "all", label: t.allRules },
                ...rules
                  .filter((r) => r.provider)
                  .map((r) => ({
                    value: r.id,
                    label: `${r.name} · ${t.providers[r.provider as Provider]}`,
                  })),
              ]}
            />
            <Select
              label={t.status}
              value={status}
              onChange={setStatus}
              options={[
                { value: "all", label: t.allStatuses },
                ...Object.entries(t.statuses).map(([value, label]) => ({
                  value,
                  label,
                })),
              ]}
            />
          </Toolbar>
          <DecisionList
            key={JSON.stringify(filters)}
            filters={filters}
            rules={rules}
            canDecide={canDecide}
            journal={journal}
            liveWrites={liveWrites}
          />
        </>
      )}
      {!journal && <SignalTasks select={select} />}
    </>
  );
}

function DecisionList({
  liveWrites,
  filters,
  rules,
  canDecide,
  journal,
}: {
  filters: {
    provider?: Provider;
    kind?: string;
    rule_id?: string;
    status?: Status;
  };
  rules: Rule[];
  canDecide: boolean;
  liveWrites?: boolean;
  journal: boolean;
}) {
  const phone = usePhoneLayout();
  const client = useQueryClient(),
    [selected, setSelected] = useState<string[]>([]),
    [inspect, setInspect] = useState<string | null>(() => new URLSearchParams(location.search).get("action"));
  const [reason, setReason] = useState("");
  const [onlyAttention, setOnlyAttention] = useState(false);
  const query = useInfiniteQuery({
    queryKey: [...queryKey, "decisions", filters, onlyAttention],
    initialPageParam: undefined as string | undefined,
    queryFn: ({ pageParam, signal }) =>
      result(
        api.GET("/v3/autopilot/decisions", {
          params: { query: { ...filters, only_attention: onlyAttention, cursor: pageParam } },
          signal,
        }),
      ),
    getNextPageParam: (last) => last.next_cursor ?? undefined,
    staleTime: 60_000,
    refetchInterval: (q) =>
      q.state.data?.pages.some((page) =>
        page.items.some((item) =>
          ["confirmed", "running"].includes(item.status),
        ),
      )
        ? 1500
        : false,
  });
  const items = query.data?.pages.flatMap((page) => page.items) ?? [];
  type Decision = (typeof items)[number];
  const selectionControl = (item: Decision) => !journal && canDecide && item.status === "draft" && item.preview.can_confirm !== false ? (
    <Checkbox
      label={`${t.select}: ${decisionName(item.preview, item.subject)}`}
      checked={selected.includes(item.id)}
      onChange={(checked) => setSelected(old => checked ? [...old, item.id] : old.filter(id => id !== item.id))}
    />
  ) : null;
  const rowActions = (item: Decision) => objectActions({
    open: () => setInspect(item.id), preview: () => setInspect(item.id),
    code: item.id, href: `/#action=${encodeURIComponent(item.id)}`,
  });
  const statusBadge = (item: Decision) => (
    <div>
    <ExplainValue request={countRequest("work_queue", { view: "decisions", record_id: item.id })} attention={item.attention}>
      {t.statuses[item.status]}
    </ExplainValue>
    {journal && (item.status === "failed" || item.status === "verify_failed") && (
      <div className="small">
        <p>{item.error || t.noFailureReason}</p>
        <p className="muted">{t.failureNext}</p>
      </div>
    )}
    {item.status === "deferred" && item.deferred_until && (
      <div>{t.deferredUntil} <DateValue value={item.deferred_until} /></div>
    )}
    {item.status === "draft" && item.returned_at && <div>{t.returned}</div>}
    </div>
  );
  const phoneColumns: ColumnDef<Decision>[] = [
    {id: "subject", header: t.subject, cell: ({row}) => decisionName(row.original.preview, row.original.subject)},
    {id: "provider", header: t.provider, cell: ({row}) => t.providers[row.original.provider]},
    {id: "kind", header: t.kind, cell: ({row}) => t.kinds[row.original.kind as Kind]},
    {id: "rule", header: t.ruleFilter, cell: ({row}) => rules.find(rule => rule.id === origin(row.original))?.name ?? t.manual},
    {id: "status", header: t.status, cell: ({row}) => statusBadge(row.original)},
  ];
  const moneyColumns = [
    { id: "before", label: t.beforeAmount },
    { id: "after", label: t.afterAmount },
    { id: "change", label: t.amountChange },
  ] as const;
  const showAmounts = !journal && items.some(({ kind }) => kind === "price" || kind === "ads_cluster_bid");
  const amountCell = (item: Decision, key: typeof moneyColumns[number]["id"]) => {
    const amounts = decisionAmounts(item.kind, item.preview);
    return amounts?.[key] ?? <span title={!amounts ? t.noAmountChange : key === "change" ? t.percentMissing : t.amountMissing}>—</span>;
  };
  if (showAmounts) phoneColumns.splice(3, 0, ...moneyColumns.map(({ id, label }): ColumnDef<Decision> => ({
    id, header: label, meta: { numeric: true }, cell: ({ row }) => amountCell(row.original, id),
  })));
  if (!journal && canDecide) phoneColumns.unshift({id: "select", header: t.select, cell: ({row}) => selectionControl(row.original)});
  const chosen = selectedActions(items, selected);
  const decide = useMutation({
    mutationFn: async (action: "confirm" | "cancel") => {
      const bidBatches = new Map<string, Decision[]>();
      for (const item of chosen) {
        if (action === "confirm" && item.kind === "ads_cluster_bid" && item.batch_id) {
          bidBatches.set(item.batch_id, [...(bidBatches.get(item.batch_id) ?? []), item]);
        }
      }
      const grouped = [...bidBatches].filter(([, items]) => items.length > 1);
      const groupedIds = new Set(grouped.flatMap(([, items]) => items.map(item => item.id)));
      const results = await Promise.allSettled([
        ...grouped.map(([batchId, items]) => decisionResult(api.POST("/v3/actions/batches/{batch_id}/confirm", {
          params: { path: { batch_id: batchId } },
          body: { versions: Object.fromEntries(items.map(item => [item.id, item.version])), reason, bid_subset: true },
        }))),
        ...chosen.filter(item => !groupedIds.has(item.id)).map((item) =>
          action === "confirm"
            ? decisionResult(
                api.POST("/v3/actions/{identity}/confirm", {
                  params: { path: { identity: item.id } },
                  body: { version: item.version, reason },
                }),
              )
            : decisionResult(
                api.POST("/v3/actions/{identity}/cancel", {
                  params: { path: { identity: item.id } },
                  body: { version: item.version, reason },
                }),
              ),
        ),
      ]);
      if (results.some((entry) => entry.status === "rejected"))
        throw new Error(t.partial);
    },
    onSuccess: () => toast.success(t.decided),
    onSettled: async () => {
      setSelected([]);
      await Promise.all([
        client.invalidateQueries({ queryKey }),
        client.invalidateQueries({ queryKey: ["platform", "actions"] }),
        client.invalidateQueries({ queryKey: ["platform", "myday"] }),
      ]);
    },
  });
  return (
    <Card
      title={journal ? t.journal : t.queue}
      className="autopilot-decision-list"
      aside={<Button onClick={() => void query.refetch()}>{t.refresh}</Button>}
    >
      <State query={query} />
      {showAmounts && items.some(item => item.kind === "price" && item.provider === "wb") && <p className="muted">{t.wbPriceBasis}</p>}
      {showAmounts && items.some(item => item.kind === "ads_cluster_bid") && <p className="muted">{t.bidUnit}</p>}
      <AttentionFilter count={query.data?.pages[0]?.attention_total} only={onlyAttention}
        onChange={(only) => { setSelected([]); setOnlyAttention(only); }} />
      {!journal &&
        canDecide &&
        items.some((item) => item.status === "draft") && (
          <div className="autopilot-actions">
            <Checkbox
              label={t.selectAll}
              showLabel
              checked={
                items.filter(canConfirm).length > 0 &&
                items
                  .filter(canConfirm)
                  .every((item) => selected.includes(item.id))
              }
              onChange={(checked) =>
                setSelected(
                  checked
                    ? items.filter(canConfirm).map((item) => item.id)
                    : [],
                )
              }
            />
            <Input
              label={f3.reason}
              value={reason}
              onChange={(e) => setReason(e.target.value)}
            />
            <span>
              {t.selection}: {chosen.length}
            </span>
            <Button
              variant="primary"
              disabled={
                !chosen.length ||
                decide.isPending ||
                chosen.some((item) => !canConfirm(item))
              }
              title={!chosen.length ? t.selectToConfirm : undefined}
              onClick={() => decide.mutate("confirm")}
            >
              {chosen.length ? confirmLabel(chosen) : t.confirm}
            </Button>
            {chosen.length > 0 && chosen.every(item => item.can_cancel === true) && <Button
              disabled={!chosen.length || decide.isPending}
              onClick={() => decide.mutate("cancel")}
            >
              {t.cancel}
            </Button>}
          </div>
        )}
      {chosen.some((item) => item.preview.calculated_economics === true) && <p role="status">{t.factsDryRun}</p>}
      {decide.error && <p role="alert">{t.partial}</p>}
      {query.data &&
        (items.length ? (
          phone ? <DataTable defaultVisible={ids => ids} tableId="autopilot.autopilot.1" data={items} columns={phoneColumns} caption={journal ? t.journal : t.queue}
            onOpen={item => setInspect(item.id)} actions={rowActions} /> : <Table
            label={journal ? t.journal : t.queue}
            headings={[
              t.select,
              t.subject,
              t.provider,
              t.kind,
              ...(showAmounts ? moneyColumns.map(({ label }) => label) : []),
              t.ruleFilter,
              t.status,
              t.actions,
            ]}
          >
            {items.map((item) => (
              <ContextMenu
                key={item.id}
                label={decisionName(item.preview, item.subject)}
                actions={rowActions(item)}
              >
                <tr data-interaction-row>
                  <td className="selection-cell">
                    {selectionControl(item)}
                  </td>
                  <th scope="row">
                    <span className="autopilot-subject" title={decisionName(item.preview, item.subject)}>
                      {decisionName(item.preview, item.subject)}
                    </span>
                  </th>
                  <td>{t.providers[item.provider]}</td>
                  <td>{t.kinds[item.kind as Kind]}</td>
                  {showAmounts && moneyColumns.map(({ id }) => <td key={id} className="numeric">{amountCell(item, id)}</td>)}
                  <td>
                    {rules.find((r) => r.id === origin(item))?.name ?? t.manual}
                  </td>
                  <td>
                    {statusBadge(item)}
                  </td>
                  <td>
                    <div className="autopilot-rule-actions">
                      <Button size="compact" onClick={() => setInspect(item.id)}>
                        {journal ? t.details : t.open}
                      </Button>
                      <ContextMenuButton />
                    </div>
                  </td>
                </tr>
              </ContextMenu>
            ))}
          </Table>
        ) : (
          <EmptyState title={t.noDecisions} reason={t.noDecisionsReason} />
        ))}
      {query.hasNextPage && (
        <Button
          disabled={query.isFetchingNextPage}
          onClick={() => void query.fetchNextPage()}
        >
          {t.loadMore}
        </Button>
      )}
      {inspect && (
        <ActionInspector
          id={inspect}
          liveWrites={liveWrites}
          canDecide={canDecide}
          close={() => setInspect(null)}
        />
      )}
    </Card>
  );
}
