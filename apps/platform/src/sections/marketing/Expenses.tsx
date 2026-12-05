import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import type { ColumnDef } from "@tanstack/react-table";
import { toast } from "sonner";
import { api } from "../../api/client";
import { date } from "../../lib/format";
import { ScreenBlock, ScreenLayout } from "../../experience/ScreenLayout";
import { DataTable } from "../../ui/data";
import { Button, ButtonGroup, Card, EmptyState, Input, Select } from "../../ui/primitives";
import { Dialog } from "../../ui/overlays";
import { m } from "./copy";
import { money } from "./model";
import type { Expense, Placement } from "./model";
import { marketingKey, MarketingState, read, useMarketingAction } from "./shared";

type Proposed = { id: string; title: string; amount_share: string | null };
type Selection = { expense: Expense; suggestion?: Proposed; placement?: string };
const pageSize = 50;

export default function MarketingExpenses({
  placements, canWrite, finance, showPlacement, placementId, clearSelection,
}: {
  placements: Placement[]; canWrite: boolean; finance: boolean; showPlacement: (id: string) => void;
  placementId: string; clearSelection: () => void;
}) {
  const [q, setQ] = useState("");
  const [offset, setOffset] = useState(0);
  const [selection, setSelection] = useState<Selection | null>(null);
  const [showImport, setShowImport] = useState(false);
  const query = useQuery({
    queryKey: [...marketingKey, "expenses", q, offset],
    queryFn: () => read(api.GET("/v3/marketing/expenses", { params: { query: { q, offset, limit: pageSize } } })),
  });
  const dismiss = useMarketingAction(({ expense, placement }: { expense: string; placement: string }) =>
    read(api.POST("/v3/marketing/expenses/dismiss", { body: { opex_entry_id: expense, placement_id: placement } })));
  const columns: ColumnDef<Expense>[] = [
    { accessorKey: "day", header: m.date, cell: ({ row }) => date(row.original.day) },
    { accessorKey: "counterparty", header: m.counterparty,
      cell: ({ row }) => <div className="m19-text">{row.original.counterparty || "—"}{row.original.note && <small className="muted">{row.original.note}</small>}
        {row.original.planned && <small className="muted">{m.plannedExpense}</small>}</div> },
    { accessorKey: "amount", header: m.amount, meta: { numeric: true }, cell: ({ row }) => money(row.original.amount) },
    { accessorKey: "remaining", header: m.remaining, meta: { numeric: true }, cell: ({ row }) => money(row.original.remaining) },
    { id: "placements", header: m.linked, cell: ({ row }) => <div className="m19-text">
      {row.original.placements.length ? row.original.placements.map(p => <button className="text-link" key={p.id} onClick={() => showPlacement(p.id)}>
        {p.title}{p.amount_share !== null && ` · ${money(p.amount_share)}`}</button>) : "—"}
    </div> },
    { id: "proposals", header: m.suggestions, cell: ({ row }) => <div className="m19-text">
      {row.original.suggestions.length ? row.original.suggestions.map(p => <div key={p.id} className="m19-proposal">
        <button className="text-link" onClick={() => showPlacement(p.id)} title={m.dateOffset(p.days)}>{p.title}</button>
        {canWrite && <ButtonGroup>
          {finance && <Button size="compact" onClick={() => setSelection({ expense: row.original, suggestion: p })}>{m.attach}</Button>}
          <Button size="compact" variant="ghost" onClick={() => dismiss.mutate({ expense: row.original.id, placement: p.id })}>{m.dismiss}</Button>
        </ButtonGroup>}
      </div>) : "—"}
    </div> },
    { id: "actions", header: m.actions, meta: { actions: true }, cell: ({ row }) => <div className="m19-text">
      {canWrite && finance && Number(row.original.remaining) > 0 &&
        <Button size="compact" onClick={() => setSelection({ expense: row.original, placement: placementId })}>{m.linkPlacement}</Button>}
      {row.original.journal_href && <a className="text-link" href={row.original.journal_href}>{m.journal}</a>}
    </div> },
  ];
  const target = placements.find(p => p.id === placementId);
  return <ScreenLayout page="sales:marketing-expenses" className="m19-layout">
    <ScreenBlock id="registry" title={m.expenses}>
      <Card title={m.expenses} className="m19-card" aside={canWrite && finance &&
        <Button size="compact" variant="primary" onClick={() => setShowImport(true)}>{m.import}</Button>}>
        {target && <div className="m19-bulk"><span>{m.place(target.title)}</span>
          <Button size="compact" variant="ghost" onClick={clearSelection}>{m.remove}</Button></div>}
        <div className="m19-search"><Input label={m.search} placeholder={m.searchExample} type="search" value={q} onChange={e => { setQ(e.target.value); setOffset(0); }} /></div>
        <MarketingState loading={query.isPending} error={query.error} retry={query.refetch}>
          <DataTable data={query.data?.items ?? []} columns={columns} caption={m.expenses} tableId="sales.marketing.expenses"
            emptyState={<EmptyState title={m.empty} reason={m.emptyExpenses} />} />
          {(offset > 0 || query.data?.has_more) && <ButtonGroup>
            <Button disabled={!offset} onClick={() => setOffset(offset - pageSize)}>{m.previousPage}</Button>
            <Button disabled={!query.data?.has_more} onClick={() => setOffset(offset + pageSize)}>{m.nextPage}</Button>
          </ButtonGroup>}
        </MarketingState>
      </Card>
    </ScreenBlock>
    {selection && <AttachDialog selection={selection} placements={placements} close={() => setSelection(null)} />}
    {showImport && <ImportDialog close={() => setShowImport(false)} />}
  </ScreenLayout>;
}

function AttachDialog({ selection, placements, close }: { selection: Selection; placements: Placement[]; close: () => void }) {
  const { expense, suggestion } = selection;
  const [placement, setPlacement] = useState(suggestion?.id || selection.placement || "all");
  const [amount, setAmount] = useState(suggestion?.amount_share ?? expense.remaining ?? "");
  const action = useMarketingAction(() => read(api.POST("/v3/marketing/expenses/attach", {
    body: { placement_id: placement, opex_entry_id: expense.id, amount_share: amount, matched_by: suggestion ? "auto_confirmed" : "manual" },
  })), close);
  return <Dialog open onOpenChange={value => !value && close()} title={m.linkPlacement}
    description={`${expense.counterparty || "—"} · ${date(expense.day)} · ${money(expense.amount)}`}>
    <form className="m19-form" onSubmit={e => { e.preventDefault(); action.mutate(); }}>
      {suggestion ? <strong>{suggestion.title}</strong> : <Select label={m.editPlacement} value={placement}
        options={[{ value: "all", label: m.choose }, ...placements.filter(p => !expense.placements.some(l => l.id === p.id))
          .map(p => ({ value: p.id, label: p.title }))]} onChange={setPlacement} />}
      <Input label={m.amountShare} hint="Укажите только часть оплаты по этому размещению. Остаток можно привязать отдельно." type="number" step="0.01" min="0.01" max={expense.remaining ?? undefined}
        value={amount} required onChange={e => setAmount(e.target.value)} />
      <Button type="submit" variant="primary" disabled={placement === "all" || action.isPending}>{m.attach}</Button>
    </form>
  </Dialog>;
}

function ImportDialog({ close }: { close: () => void }) {
  const query = useQuery({
    queryKey: [...marketingKey, "import"], staleTime: 0,
    queryFn: () => read(api.GET("/v3/marketing/import/preview")),
  });
  const apply = useMarketingAction((preview_hash: string) => read(api.POST("/v3/marketing/import/apply", {
    body: { preview_hash },
  })), value => { toast.success(`${m.imported} · ${value.created}`); close(); });
  const data = query.data;
  return <Dialog open title={m.importTitle} description={m.importDescription} onOpenChange={value => !value && close()}>
    <MarketingState loading={query.isPending} error={query.error} retry={query.refetch}>
      {data && <div className="m19-form">
        <p>{m.creators} · {data.creators.length} · {m.placements} · {data.items.length}</p>
        {data.items.length ? <ul className="m19-import-results">{data.items.map(item => <li key={item.expense_id}>
          {date(item.day)} · {item.creator_name} · {money(item.amount_share)}
        </li>)}</ul> : <EmptyState title={m.empty} reason={m.importEmpty} />}
        {data.skipped > 0 && <small className="muted">{m.skipped} · {data.skipped}</small>}
        <Button variant="primary" disabled={!data.items.length || apply.isPending || query.isFetching}
          onClick={() => apply.mutate(data.preview_hash)}>{m.apply}</Button>
      </div>}
    </MarketingState>
  </Dialog>;
}
