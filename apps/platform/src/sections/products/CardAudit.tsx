import { FieldHelp } from "../../help/FieldHelp";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertCircle, AlertTriangle, CheckCircle2, CircleHelp, Settings2 } from "lucide-react";
import { toast } from "sonner";
import { api } from "../../api/client";
import { ApiError } from "../../api/result";
import { DrillLink, useScreenParams } from "../../experience/Navigation";
import { date, money } from "../../lib/format";
import { result, type Me } from "../../shell/model";
import { QueryState } from "../../shell/Screens";
import { Button, Card, Checkbox, EmptyState, Kpi, MarketplaceTag, Select } from "../../ui/primitives";
import { TableRows } from "../../ui/TableRows";
import { FilterBar } from "../../ui/FilterBar";
import { usePhoneLayout } from "../../ui/usePhoneLayout";
import { auditCopy as t, auditExplanation, auditHref, auditSection, groups, type AuditGroup, type AuditItem } from "./audit-model";
import { providerName } from "./model";
import "./card-audit.css";

const providers = ["wb", "ozon", "ym"] as const;
const groupKeys = Object.keys(groups) as AuditGroup[];
const marketOptions = providers.map(value => ({ value, label: providerName(value) }));
const windows = [7, 14, 28, 56, 90];
const statusIcon = { ok: CheckCircle2, warning: AlertTriangle, error: AlertCircle, no_data: CircleHelp, not_configured: Settings2 };
const evidenceNumber = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 8 });
const periodLabel = (since: string, until: string) => since === until ? date(since) : `${date(since)} – ${date(until)}`;

function WindowPicker({ days, setDays, period }: { days?: number; period?: { since: string; until: string }; setDays: (days?: number) => void }) {
  const allowed = days !== undefined && !windows.includes(days) ? [...windows, days].sort((a, b) => a - b) : windows;
  return <Select label={t.period} value={days === undefined ? "default" : String(days)}
    onChange={value => setDays(value === "default" ? undefined : Number(value))}
    options={[{ value: "default", label: t.defaultDays(days === undefined && period ? Math.round((Date.parse(period.until) - Date.parse(period.since)) / 86_400_000) + 1 : undefined) }, ...allowed.map(value => ({ value: String(value), label: t.days(value) }))]} />;
}

function Evidence({ item }: { item: AuditItem }) {
  if (!item.evidence.length) return null;
  return <dl className="card-audit-evidence">
    {item.evidence.map((entry, index) => <div key={index}>
      <dt>{entry.label} <small>{entry.source} · {periodLabel(entry.since, entry.until)}</small></dt>
      <dd>{!["Артикул площадки", "Оффер"].includes(entry.label) && /^-?\d+(?:\.\d+)?$/.test(entry.value)
        ? entry.label.includes("₽") ? money(Number(entry.value)) : evidenceNumber.format(Number(entry.value))
        : entry.value}</dd>
    </div>)}
  </dl>;
}

function Finding({ item, id, days }: { item: AuditItem; id: string; days?: number }) {
  const client = useQueryClient();
  const task = useMutation({
    mutationFn: () => result(api.POST("/v3/products/{sku}/audit/tasks", {
      params: { path: { sku: id } }, body: { provider: item.provider, code: item.code, days },
    })),
    onSuccess: value => {
      toast.success(value.created ? t.taskCreated : t.taskExists);
      void client.invalidateQueries({ queryKey: ["platform", "tasks"] });
    },
    onError: error => toast.error(error instanceof ApiError && typeof error.detail === "string" ? error.detail : t.taskError),
  });
  const Icon = statusIcon[item.status];
  return <li className="card-audit-finding">
    <div className="card-audit-finding-head">
      <h3>{item.title}</h3>
      <MarketplaceTag market={item.provider} />
      <span className="card-audit-status" data-status={item.status}>
        <Icon size={16} aria-hidden="true" />{t.statuses[item.status]}
      </span>
    </div>
    <p>{item.detail}{item.fix.hint_link && <> <a href={item.fix.hint_link}>{t.marginTarget}</a></>}</p>
    <Evidence item={item} />
    {item.impact_rub !== null && <strong>{t.impact} · {money(Number(item.impact_rub))}</strong>}
    <div className="card-audit-actions">
      <Button asChild size="compact"><a href={item.fix.href}>
        {item.status === "not_configured" ? t.configure : t.fix}
      </a></Button>
      {task.data?.can_open ? <Button asChild size="compact">
        <a href={`/tasks/${encodeURIComponent(task.data.id)}`}>{t.openTask}</a>
      </Button> : task.data ? <span role="status">{task.data.created ? t.taskCreated : t.taskExists}</span>
      : item.fix.can_create_task && <Button size="compact" disabled={task.isPending}
        onClick={() => task.mutate()}>{t.createTask}</Button>}
    </div>
  </li>;
}

export function ProductAudit({ id, me }: { id: string; me: Me }) {
  const params = useScreenParams();
  const [days, setDays] = useState<number | undefined>(() => {
    const value = Number(params.get("auditDays"));
    return Number.isInteger(value) && value >= 1 && value <= 90 ? value : undefined;
  });
  const [provider, setProvider] = useState(params.get("auditProvider") ?? "all");
  const query = useQuery({
    queryKey: ["platform", "card-audit", me.id, id, days],
    queryFn: ({ signal }) => result(api.GET("/v3/products/{sku}/audit", {
      params: { path: { sku: id }, query: { days } }, signal,
    })),
  });
  const audit = query.data;
  const summary = audit?.summary;
  const allowed = audit?.providers.filter(value => providers.includes(value)) ?? [];
  const selected = allowed.some(value => value === provider) ? provider : "all";
  const orderedGroups = [...new Set(audit?.items
    .filter(item => selected === "all" || selected === item.provider)
    .map(item => item.group))];
  return <section className="card-audit stack" aria-label={t.tab}>
    <div className="card-audit-filters">
      <WindowPicker days={days} period={audit?.period} setDays={setDays} />
      {allowed.length > 1 && <Select label={t.provider} value={selected} onChange={setProvider}
        options={[{ value: "all", label: t.allProviders }, ...marketOptions.filter(option => allowed.includes(option.value))]} />}
      {audit && <p className="muted">{periodLabel(audit.period.since, audit.period.until)}</p>}
    </div>
    <QueryState pending={query.isPending} error={query.error} retry={() => void query.refetch()} />
    {audit?.reason && <EmptyState title={t.noData} reason={audit.reason} />}
    {audit && summary && !audit.reason && <>
      <div className="kpi-grid card-audit-kpis">
        <Kpi label={t.score} value={summary.score === null ? t.noData : `${summary.score} / 100`}
          explain={auditExplanation(audit, "score")} hint={t.scoreHint} note={t.coverage(summary.checked, summary.no_data)} />
        <Kpi label={t.errors} value={summary.errors} />
        <Kpi label={t.warnings} value={summary.warnings} />
        {audit.finance_visible && <Kpi label={t.impact}
          value={summary.impact_rub === null ? t.noData : money(Number(summary.impact_rub))}
          hint={summary.impact_rub === null ? t.absentImpact : undefined}
          explain={auditExplanation(audit, "impact_rub")} />}
      </div>
      {orderedGroups.map(group => {
        const { measured, missing, unconfigured } = auditSection(audit.items, group, selected);
        return <Card key={group} title={groups[group]}>
          {measured.length > 0 && <ul className="card-audit-findings">
            {measured.map(item => <Finding key={`${item.provider}:${item.code}`} item={item} id={id} days={days} />)}
          </ul>}
          {missing.length > 0 && <details className="card-audit-missing">
            <summary>{t.noData} · {missing.length}</summary>
            <ul className="card-audit-findings">
              {missing.map(item => <Finding key={`${item.provider}:${item.code}`} item={item} id={id} days={days} />)}
            </ul>
          </details>}
          {unconfigured.length > 0 && <details className="card-audit-missing">
            <summary>{t.notConfigured(unconfigured.length)}</summary>
            <ul className="card-audit-findings">
              {unconfigured.map(item => <Finding key={`${item.provider}:${item.code}`} item={item} id={id} days={days} />)}
            </ul>
          </details>}
        </Card>;
      })}
    </>}
  </section>;
}

export function AuditRegistry({ me }: { me: Me }) {
  const phone = usePhoneLayout();
  const [provider, setProvider] = useState<"all" | typeof providers[number]>("all");
  const [category, setCategory] = useState("all");
  const [group, setGroup] = useState<"all" | AuditGroup>("all");
  const [errors, setErrors] = useState(false);
  const finance = me.permissions.includes("finance.read");
  const [sort, setSort] = useState(finance ? "impact" : "score");
  const [days, setDays] = useState<number>();
  const [offset, setOffset] = useState(0);
  const query = useQuery({
    queryKey: ["platform", "card-audit", me.id, { provider, category, group, errors, sort, offset, days }],
    queryFn: ({ signal }) => result(api.GET("/v3/products/audit", {
      params: { query: {
        provider, category: category === "all" ? undefined : category, group: group === "all" ? undefined : group,
        errors_only: errors, sort: sort === "impact" ? "impact" : "score", direction: sort === "score" ? "asc" : "desc",
        days, offset,
      } }, signal,
    })),
  });
  const data = query.data;
  const categories = [...new Set([...(data?.categories ?? []), ...(category === "all" ? [] : [category])])];
  const reset = <T,>(change: (value: T) => void, value: T) => { change(value); setOffset(0); };
  const fields = [
    <Select key="provider" label={t.provider} value={provider} onChange={value => {
      reset(setProvider, value as typeof provider); setCategory("all");
    }} options={[{ value: "all", label: t.allProviders }, ...marketOptions]} />,
    <Select key="category" label={t.category} value={category} onChange={value => reset(setCategory, value)}
      options={[{ value: "all", label: t.allCategories }, ...categories.map(value => ({ value, label: value }))]} />,
    <Select key="group" label={t.group} value={group} onChange={value => reset(setGroup, value as typeof group)}
      options={[{ value: "all", label: t.allGroups }, ...groupKeys.map(value => ({ value, label: groups[value] }))]} />,
    <Select key="sort" label={t.sort} value={sort} onChange={value => reset(setSort, value)}
      options={[...(finance ? [{ value: "impact", label: t.impactSort }] : []),
        { value: "score", label: t.scoreSort }, { value: "score-desc", label: t.scoreDesc }]} />,
    <WindowPicker key="days" days={days} period={data?.period} setDays={value => reset(setDays, value)} />,
    <Checkbox key="errors" label={t.onlyErrors} checked={errors} onChange={value => reset(setErrors, value)} showLabel />,
  ];
  const active = [provider !== "all", category !== "all", group !== "all", days !== undefined, errors].filter(Boolean).length;
  return <section className="card-audit stack" aria-label={t.registry}>
    {phone ? <FilterBar count={active}>{fields}</FilterBar> : <div className="card-audit-filters">{fields}</div>}
    <QueryState pending={query.isPending} error={query.error} retry={() => void query.refetch()} />
    {data && <>
      <p className="muted" aria-live="polite">{t.count(data.total, data.attention_total)} · {periodLabel(data.period.since, data.period.until)}</p>
      {data.items.length ? <TableRows tableId="products.card-audit" caption={t.registry}
        headings={[t.sku, t.provider, t.score, t.errors, t.main, ...(data.finance_visible ? [t.impact] : [])]}
        columnIds={["sku", "provider", "score", "errors", "main", "impact"]}
        columnKinds={["text", "text", "number", "number", "text", "money"]}>
        {data.items.map(row => <tr key={`${row.sku_id}:${row.provider}`}>
          <td><DrillLink href={auditHref(row.sku_id, row.provider, days)} title={row.name}
            object={{ id: row.sku_id, kind: "product", title: row.name }}>
            {row.name}</DrillLink><small className="card-audit-code">{row.sku_code}</small></td>
          <td><MarketplaceTag market={row.provider} /></td>
          <td>
            {row.summary.score === null ? t.noData : <FieldHelp title={t.score} text={t.scoreHint} inline={`${row.summary.score} / 100`} />}
            {row.summary.low_coverage && <small className="card-audit-code">{t.lowCoverage} · {t.coverage(row.summary.checked, row.summary.no_data)}</small>}
          </td>
          <td>{row.summary.checked ? row.summary.errors : t.noData}</td>
          <td>{row.main_issue ?? (row.summary.checked ? t.noIssues : t.noData)}</td>
          {data.finance_visible && <td>{row.summary.impact_rub === null ? <FieldHelp title={t.impact} text={t.absentImpact} inline={t.noData} /> : money(Number(row.summary.impact_rub))}</td>}
        </tr>)}
      </TableRows> : <EmptyState title={t.noData} reason={t.empty} />}
      {(offset > 0 || data.next_offset !== null) && <div className="card-audit-actions">
        {offset > 0 && <Button onClick={() => setOffset(Math.max(0, offset - 50))}>{t.previous}</Button>}
        {data.next_offset !== null && <Button onClick={() => setOffset(data.next_offset!)}>{t.next}</Button>}
      </div>}
    </>}
  </section>;
}
