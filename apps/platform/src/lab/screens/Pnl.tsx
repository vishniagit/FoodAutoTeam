import { copy2 } from "../../i18n/iteration2";
import { copy3 } from "../../i18n/iteration3";
import { useState } from "react";
import { data } from "../content";
import { c } from "../../i18n/real";
import { Amount, change, n, Waterfall } from "../insights";
import {
  Badge,
  Button,
  Card,
  Input,
  Kpi,
  Money,
  Toolbar,
} from "../../ui/primitives";
import { DataTable } from "../../ui/data";
import { Dialog } from "../../ui/overlays";
import { Plus } from "lucide-react";
import { date } from "../../lib/format";
export default function Pnl() {
  const [edit, setEdit] = useState(false),
    [amount, setAmount] = useState(""),
    [reason, setReason] = useState(""),
    [saved, setSaved] = useState<number | null>(null);
  const oct = data.pnl.oct,
    sep = data.pnl.sep;
  const rows = oct.rows.map((r) => ({
    ...r,
    previous: sep.rows.find((s) => s.id === r.id)?.amount ?? null,
  }));
  const sales = rows.find((r) => r.id === "sales")!,
    cogs = rows.find((r) => r.id === "cogs")!;
  const result = oct.totals.find((t) => t.key === "before_tax")!;
  const net = oct.totals.find((t) => t.key === "net_revenue")!;
  const gross = oct.totals.find((t) => t.key === "gross_profit")!;
  const contribution = oct.totals.find((t) => t.key === "contribution")!;
  const draftHint = (t: typeof result) =>
    t.amount === null
      ? copy3.filled(t.knownCount, t.rowCodes.length)
      : c.complete;
  return (
    <div className="stack dashboard-gap">
      <div className="pnl-intro">
        <div>
          <span className="eyebrow">{copy2.s094}</span>
          <h2>{copy2.s095}</h2>
          <p>{copy2.s096}</p>
        </div>
        <Badge tone="warning">{copy2.s097}</Badge>
      </div>
      <Toolbar>
        <Badge tone="info">{c.compare}</Badge>
        <span className="grow" />
        <Button onClick={() => setEdit(true)} icon={<Plus size={16} />}>
          {copy2.s098}
        </Button>
        <Button disabled title={copy2.s099}>
          {copy2.s100}
        </Button>
      </Toolbar>
      <div className="kpi-grid">
        <Kpi
          label={copy3.netRevenue}
          value={<Amount value={net.amount ?? net.draft} />}
          change={change(
            n(data.october.total.revenue),
            sales.previous !== null
              ? sales.previous -
                  (sep.rows.find((r) => r.id === "returns")?.amount ?? 0)
              : null,
          )}
          values={data.october.daily
            .slice(-30)
            .map((d) => n(d.revenue)! / 1000)}
          trendLabels={data.october.daily.slice(-30).map((d) => date(d.day))}
          hint={draftHint(net)}
        />
        <Kpi
          label={c.cost}
          value={<Amount value={cogs.amount} />}
          change={change(cogs.amount, cogs.previous)}
          hint={cogs.status === "partial" ? copy2.s103 : c.complete}
        />
        <Kpi
          label={copy3.grossProfit}
          value={<Amount value={gross.amount ?? gross.draft} />}
          hint={draftHint(gross)}
        />
        <Kpi
          label={copy3.contribution}
          value={<Amount value={contribution.amount ?? contribution.draft} />}
          hint={draftHint(contribution)}
        />
        <Kpi
          label={copy2.s104}
          value={<Amount value={result.amount ?? result.draft} />}
          hint={draftHint(result)}
        />
        <Kpi
          label={copy2.s105}
          value={`${rows.filter((r) => r.status === "complete").length} / ${rows.length}`}
          hint={copy2.s106}
        />
      </div>
      <Waterfall />
      <Card
        title={copy2.s107}
        aside={<span className="small muted">{copy2.s108}</span>}
      >
        <DataTable
          data={rows}
          caption={copy2.s109}
          columns={[
            { accessorKey: "label", header: copy2.s110 },
            {
              accessorKey: "previous",
              header: copy2.s111,
              cell: ({ row }) =>
                row.original.previous === null ? (
                  <span title={row.original.blockers.join("; ")}>
                    {copy3.unknown}
                  </span>
                ) : (
                  <Money value={row.original.previous} />
                ),
            },
            {
              accessorKey: "amount",
              header: copy2.s112,
              cell: ({ row }) =>
                row.original.amount === null ? (
                  <span title={row.original.blockers.join("; ")}>
                    {copy3.unknown}
                  </span>
                ) : (
                  <Money value={row.original.amount} />
                ),
            },
            {
              id: "deviation",
              header: copy2.s113,
              cell: ({ row }) =>
                row.original.amount === null ||
                row.original.previous === null ? (
                  <span>{copy3.unknown}</span>
                ) : (
                  <Money
                    value={
                      row.original.amount !== null &&
                      row.original.previous !== null
                        ? row.original.amount - row.original.previous
                        : null
                    }
                  />
                ),
            },
            {
              accessorKey: "status",
              header: copy2.s114,
              cell: ({ row }) => (
                <Badge
                  tone={
                    row.original.status === "complete"
                      ? "success"
                      : row.original.status === "missing"
                        ? "danger"
                        : "warning"
                  }
                >
                  {row.original.status === "complete"
                    ? c.complete
                    : row.original.status === "missing"
                      ? c.missing
                      : c.partial}
                </Badge>
              ),
            },
            {
              id: "issues",
              header: copy2.s115,
              cell: ({ row }) => (
                <span
                  className="pnl-issue"
                  title={
                    row.original.blockers.join("; ") ||
                    row.original.issues.join("; ") ||
                    row.original.source ||
                    undefined
                  }
                >
                  {row.original.blockers[0] ||
                    row.original.issues[0] ||
                    row.original.source}
                </span>
              ),
            },
          ]}
        />
      </Card>
      <Card title={copy2.s116}>
        <div className="pnl-totals">
          {oct.totals.map((t) => (
            <div key={t.key}>
              <span>{t.label}</span>
              <Money value={t.amount ?? t.draft} />
              <small title={t.formula}>{draftHint(t)}</small>
            </div>
          ))}
        </div>
      </Card>
      {saved !== null && (
        <Card title={copy2.s117}>
          <div className="row-between">
            <strong>{reason}</strong>
            <Money value={-saved} />
            <Badge tone="info">{copy2.s118}</Badge>
          </div>
        </Card>
      )}
      <Dialog
        open={edit}
        onOpenChange={setEdit}
        title={copy2.s098}
        description={c.changesLocal}
      >
        <Input
          label={copy2.s119}
          type="number"
          value={amount}
          onChange={(e) => setAmount(e.target.value)}
        />
        <Input
          label={copy2.s120}
          value={reason}
          onChange={(e) => setReason(e.target.value)}
        />
        <Button
          variant="primary"
          disabled={
            !reason.trim() || !amount || !Number.isFinite(Number(amount))
          }
          onClick={() => {
            setSaved(Number(amount));
            setEdit(false);
          }}
        >
          {copy2.s121}
        </Button>
      </Dialog>
    </div>
  );
}
