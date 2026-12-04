import { blockTitle, layoutCopy } from "../../experience/layout-copy";
import { ScreenLayout, ScreenBlock } from "../../experience/ScreenLayout";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { DrillLink, useScreenParams } from "../../experience/Navigation";
import { Badge, Button, Card } from "../../ui/primitives";
import { Inspector } from "../../ui/overlays";
import { p23 as t } from "../../i18n/p23";
import { f } from "./copy";
import { list, record, response, text, monthLabel, number, totalValue, type Data } from "./model";
import { State, NoData, Table, Value, financeKey } from "./shared";
import { expenseCategory, sourceDestination } from "./source-model";

/** Drill the core's actual breakdown; P&L codes are not journal category codes. */
export default function SourceDrill({ month }: { month: string }) {
  const params = useScreenParams(),
    code = params.get("source") ?? "",
    structure = params.get("structure"),
    group = params.get("group") ?? (!code && !structure ? "result" : "");
  const [selected, select] = useState<Data | null>(null);
  const pnl = useQuery({
    queryKey: [...financeKey, "source", month],
    enabled: !structure,
    queryFn: () =>
      response(api.GET("/v3/pnl", { params: { query: { months: month } } })),
  });
  const costs = useQuery({
    queryKey: [...financeKey, "source-structure", month],
    enabled: !!structure,
    queryFn: () =>
      response(
        api.GET("/v3/finance/structure", {
          params: { query: { period: month } },
        }),
      ),
  });
  const dictionary = useQuery({
    queryKey: [...financeKey, "dictionary"],
    queryFn: () => response(api.GET("/v3/finance/dictionary")),
  });
  const row = structure
    ? costs.data?.rows.find((row) => row.key === structure)
    : pnl.data?.months[0]?.rows.find((row) => row.code === code);
  const monthData = pnl.data?.months[0];
  const waterfall = monthData?.waterfall_groups?.find(
    (item) => item.code === group,
  );
  const beforeTax = monthData?.totals.find((item) => item.key === "before_tax");
  const kinds: Record<string, string[]> = {
    revenue: ["revenue"],
    costs: ["goods"],
    marketplaces: ["marketplace", "promotion"],
    company: ["company", "depreciation", "financing"],
  };
  const stages = (monthData?.totals ?? []).filter(({ key }) =>
    ["net_revenue", "gross_profit", "contribution", "before_tax"].includes(key),
  );
  const groupRows = monthData?.rows.filter(
    (item) =>
      beforeTax?.row_codes.includes(item.code) &&
      item.contributing &&
      (group === "result" || kinds[group ?? ""]?.includes(item.group)),
  );
  const seen = new Set<string>();
  const breakdown = group === "result"
    ? stages.map((total) => {
        const rows = groupRows?.filter((item) => total.row_codes.includes(item.code) && !seen.has(item.code)) ?? [];
        rows.forEach(({ code }) => seen.add(code));
        return { total, rows };
      })
    : [{ total: undefined, rows: groupRows ?? [] }];
  const source = record(record(row).auto);
  const parts = structure
    ? Object.entries(record(record(row).by_provider)).map(
        ([provider, value]) => ({
          ...record(value),
          label:
            f.providers[provider as keyof typeof f.providers] ??
            t.providerSource,
          amount: typeof value === "object" ? record(value).amount : value,
          note: record(row).source,
        }),
      )
    : list(source.details);
  const categories = dictionary.data?.categories ?? [];
  const category = expenseCategory(
    structure ?? code,
    text(record(row).label, ""),
    categories,
  );
  const destination = sourceDestination(text(source.href, ""), month, code);
  const related = (part: Data) => {
    const category = expenseCategory("", text(part.label, ""), categories);
    return category
      ? `/finance?tab=expenses&month=${month}&category=${encodeURIComponent(category)}`
      : sourceDestination(text(part.href, ""), month, code);
  };
  return (
    <ScreenLayout page="finance:source" className="stack">
      <State query={structure ? costs : pnl} />
      {waterfall && (
        <ScreenBlock
          id="details"
          title={blockTitle(
            `${group === "result" ? f.profitBreakdown : waterfall.label} · ${monthLabel(month)}`,
            layoutCopy.details,
          )}
        >
          <Card title={`${group === "result" ? f.profitBreakdown : waterfall.label} · ${monthLabel(month)}`}>
          <Value value={waterfall.amount} />
          <Table tableId="finance.source-drill.1"
            caption={t.sourceDetails}
            headings={[t.sourceArticle, f.breakdownResult]}
          >
            {breakdown.flatMap(({ rows, total }) => [
              ...rows.map((item) => {
                const amount = number(item.amount);
                const effect = amount === null ? null : amount * item.sign;
                const label = f.breakdownLabels[item.code as keyof typeof f.breakdownLabels] ?? item.label;
                return (
                  <tr key={item.code}>
                    <th scope="row">
                      <DrillLink href={`/finance?tab=source&month=${month}&source=${encodeURIComponent(item.code)}`} title={label} />
                    </th>
                    <td className="numeric">
                      {effect === null ? null : effect < 0 || effect === 0 && item.sign < 0 ? "− " : "+ "}
                      <Value value={effect === null ? null : Math.abs(effect)} reason={item.issues[0]?.title} />
                    </td>
                  </tr>
                );
              }),
              ...(total ? [(
                <tr key={total.key}>
                  <th scope="row">= {total.key === "before_tax" ? f.breakdownBeforeTax : total.label}</th>
                  <td className="numeric"><strong><Value value={totalValue(total)} /></strong>{!total.complete && <small className="p6-cell-status">{f.preliminary}</small>}</td>
                </tr>
              )] : []),
            ])}
          </Table>
          {!groupRows?.length && <NoData reason={t.noBreakdown} />}
        </Card>
        </ScreenBlock>
      )}
      {row && (
        <>
          <ScreenBlock
            id="details-1"
            title={blockTitle(
              `${text(record(row).label)} · ${monthLabel(month)}`,
              layoutCopy.details,
            )}
          >
            <Card
            title={`${text(record(row).label)} · ${monthLabel(month)}`}
            aside={
              <Badge tone={record(row).complete ? "success" : "warning"}>
                {record(row).complete ? f.confirmed : f.preliminary}
              </Badge>
            }
          >
            <p>{text(source.source ?? record(row).source, "")}</p>
            <p>
              <Value value={record(row).amount} />
            </p>
            <p className="muted small">
              {text(source.calculation ?? source.details_note, "")}
            </p>
            {category && (
              <DrillLink
                href={`/finance?tab=expenses&month=${month}&category=${encodeURIComponent(category)}`}
                title={t.openJournal}
              />
            )}
            {!category && destination && (
              <DrillLink href={destination} title={t.openSource} />
            )}
          </Card>
          </ScreenBlock>
          {parts.length ? (
            <ScreenBlock
              id="registry"
              title={blockTitle(t.sourceDetails, layoutCopy.registry)}
            >
              <Table tableId="finance.source-drill.2"
              caption={t.sourceDetails}
              headings={[
                t.sourceArticle,
                t.sourceAmount,
                t.sourceNote,
                t.openSource,
              ]}
            >
              {parts.map((part, index) => (
                <tr key={index}>
                  <th scope="row">
                    <Button variant="ghost" onClick={() => select(part)}>
                      {text(part.label)}
                    </Button>
                  </th>
                  <td>
                    <Value value={part.amount} />
                  </td>
                  <td>{text(part.note, "")}</td>
                  <td>
                    {related(part) && (
                      <DrillLink href={related(part)!} title={t.openSource} />
                    )}
                  </td>
                </tr>
              ))}
            </Table>
            </ScreenBlock>
          ) : (
            <NoData reason={text(source.details_note, t.noBreakdown)} />
          )}
          {record(record(row).manual).source_note && (
            <p>{text(record(record(row).manual).source_note)}</p>
          )}
        </>
      )}
      {!row && !waterfall && !(structure ? costs.isPending : pnl.isPending) && (
        <NoData reason={t.noBreakdown} />
      )}
      <Inspector
        open={!!selected}
        onOpenChange={(open) => {
          if (!open) select(null);
        }}
        title={text(selected?.label, t.sourceDetails)}
      >
        {selected && (
          <div className="stack">
            <p>{monthLabel(month)}</p>
            <Value value={selected.amount} />
            <p>{text(selected.note, t.noBreakdown)}</p>
            {related(selected) && (
              <DrillLink href={related(selected)!} title={t.openSource} />
            )}
          </div>
        )}
      </Inspector>
    </ScreenLayout>
  );
}
