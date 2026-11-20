import { ExplainValue } from "../../explain/ExplainValue";
import { countRequest } from "../../explain/operational";
import { AttentionFilter, useAttentionFilter } from "../../explain/AttentionFilter";
import { AttentionLabel } from "../../explain/AttentionLabel";
import { decisionResult, DecisionError } from "./decision-result";
import DecisionPreview from "./DecisionPreview";
import { decisionName } from "./decision-preview";
import { f3 } from "./f3-copy";
import TaskRules from "./TaskRules";
import Automations from "../automation/Automations";
import { k10 } from "../automation/copy";
import { tt as taskCopy } from "../tasks/tools-copy";
import { useState, type FormEvent } from "react";
import {
  useInfiniteQuery,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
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
import { result, type Me, type SearchItem } from "../../shell/model";
import { money } from "../../lib/format";
import {
  Badge,
  Button,
  Card,
  Checkbox,
  EmptyState,
  Input,
  Select,
  Switch,
  Toolbar,
} from "../../ui/primitives";
import { Dialog, Inspector } from "../../ui/overlays";
import { Tabs } from "../../ui/ContentTabs";
import {
  DateValue,
  Failure,
  Missing,
  State,
  Table,
  record,
} from "../../ui/Operations";
import { t } from "./copy";
import {
  canConfirm,
  decimal,
  defaultSettings,
  displayReason,
  identifiers,
  origin,
  queryKey,
  selectedActions,
  type Kind,
  type Provider,
  type Rule,
  type RuleAccount,
  type Settings,
  type Status,
  type Tab,
} from "./model";
import "./autopilot.css";

export default function Autopilot({
  me,
  select,
}: {
  me: Me;
  select: (item: SearchItem) => void;
}) {
  const [tab, setTab] = useState<Tab | "task-rules" | "automations">(() =>
    (new URLSearchParams(location.search).get("tab") || "rules") as Tab | "task-rules" | "automations"),
    [editing, setEditing] = useState<Rule | "new" | null>(null),
    [trial, setTrial] = useState<Rule | null>(null);
  const rules = useQuery({
    queryKey: [...queryKey, "rules"],
    enabled: tab !== "automations",
    queryFn: ({ signal }) => result(api.GET("/v3/autopilot/rules", { signal })),
    staleTime: 60_000,
  });
  return (
    <div className="autopilot stack dashboard-gap" data-autopilot={tab}>
      <Tabs
        label={t.title}
        value={tab}
        onChange={(value) => setTab(value as Tab | "task-rules" | "automations")}
        items={[
          ...(["rules", "queue", "journal"] as const).map((value) => ({
            value,
            label: t[value],
          })),
          { value: "task-rules", label: taskCopy.rules },
          { value: "automations", label: k10.automations },
        ]}
      />
      {tab === "automations" ? <Automations me={me} /> : tab === "task-rules" ? (
        <TaskRules />
      ) : tab === "rules" ? (
        <>
          <Toolbar>
            <p className="muted">{t.hint}</p>
            <Button onClick={() => void rules.refetch()}>{t.refresh}</Button>
            {rules.data?.can_configure && (
              <Button variant="primary" onClick={() => setEditing("new")}>
                {t.newRule}
              </Button>
            )}
          </Toolbar>
          <State query={rules} />
          {rules.data &&
            (rules.data.items.length ? (
              <Card title={t.rules}>
                <Table
                  label={t.rules}
                  headings={[
                    t.name,
                    t.condition,
                    t.effect,
                    t.status,
                    t.lastRun,
                    t.count,
                    t.actions,
                  ]}
                >
                  {rules.data.items.map((rule) => (
                    <tr key={rule.id}>
                      <th scope="row">
                        {rule.name}
                        {rule.provider && (
                          <small className="muted">
                            {" "}
                            · {t.providers[rule.provider as Provider]}
                          </small>
                        )}
                      </th>
                      <td>{rule.condition}</td>
                      <td>{rule.effect}</td>
                      <td>
                        <Badge tone={rule.enabled ? "success" : "neutral"}>
                          {rule.enabled ? t.enabled : t.disabled}
                        </Badge>
                      </td>
                      <td>
                        <DateValue value={rule.last_run_at} time />
                      </td>
                      <td>
                        {rule.kind === "stock_low" ||
                        rule.kind === "content" ? (
                          <Missing reason={t.task} />
                        ) : (
                          rule.draft_count
                        )}
                      </td>
                      <td>
                        <div className="autopilot-actions">
                          <Button
                            size="compact"
                            onClick={() => setTrial(rule)}
                            disabled={!Object.hasOwn(t.ruleKinds, rule.kind)}
                          >
                            {t.trial}
                          </Button>
                          {rules.data.can_configure && (
                            <Button
                              size="compact"
                              onClick={() => setEditing(rule)}
                              disabled={!Object.hasOwn(t.ruleKinds, rule.kind)}
                            >
                              {t.editRule}
                            </Button>
                          )}
                        </div>
                      </td>
                    </tr>
                  ))}
                </Table>
              </Card>
            ) : (
              <EmptyState title={t.noRules} reason={t.noRulesReason} />
            ))}
        </>
      ) : (
        <Decisions
          key={tab}
          journal={tab === "journal"}
          rules={rules.data?.items ?? []}
          canDecide={rules.data?.can_decide ?? false}
          canRead={me.permissions.includes("mp_actions.read")}
          select={select}
        />
      )}
      {editing && (
        <RuleEditor
          rule={editing === "new" ? null : editing}
          accountOptions={rules.data?.accounts ?? []}
          close={() => setEditing(null)}
        />
      )}
      {trial && (
        <RuleTrial
          rule={trial}
          canCreate={rules.data?.can_configure ?? false}
          close={() => setTrial(null)}
          created={() => {
            setTrial(null);
            setTab("queue");
          }}
        />
      )}
    </div>
  );
}

function RuleEditor({
  rule,
  close,
  accountOptions,
}: {
  rule: Rule | null;
  close: () => void;
  accountOptions: RuleAccount[];
}) {
  const client = useQueryClient();
  const [kind, setKind] = useState(rule?.kind ?? "price"),
    [provider, setProvider] = useState(rule?.provider ?? "wb"),
    [enabled, setEnabled] = useState(rule?.enabled ?? true);
  const [step, setStep] = useState(String(rule?.settings.max_step_pct ?? "5")),
    [margin, setMargin] = useState(
      String(rule?.settings.min_margin_pct ?? "15"),
    );
  const [scope, setScope] = useState(
      Array.isArray(rule?.settings.sku_ids)
        ? rule.settings.sku_ids.join(", ")
        : "",
    ),
    [accounts, setAccounts] = useState(
      Array.isArray(rule?.settings.account_ids)
        ? rule.settings.account_ids.join(", ")
        : "",
    );
  const [stock, setStock] = useState(String(rule?.settings.threshold ?? "100")),
    [schedule, setSchedule] = useState(
      String(rule?.settings.schedule_minutes ?? "0"),
    ),
    [note, setNote] = useState("");
  const save = useMutation({
    mutationFn: async () => {
      if (kind === "stock_low")
        return result(
          api.PUT("/v3/autopilot/rules/stock", {
            body: {
              version: rule?.version ?? 0,
              enabled,
              threshold: Number(stock),
              schedule_minutes: Number(schedule),
              source_note: note,
              idempotency_key: crypto.randomUUID(),
            },
          }),
        );
      const settings: Settings = {
        ...defaultSettings,
        ...rule?.settings,
        max_step_pct: step,
        min_margin_pct: margin,
        sku_ids: identifiers(scope),
        account_ids: identifiers(accounts),
      };
      return result(
        api.PUT("/v3/autopilot/rules/policy", {
          body: {
            kind: kind as "price" | "reply" | "content",
            provider: provider as "wb" | "ozon",
            version: rule?.version ?? 0,
            enabled,
            settings,
          },
        }),
      );
    },
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey });
      toast.success(t.saved);
      close();
    },
  });
  const valid =
    kind === "stock_low"
      ? /^\d+$/.test(stock) &&
        Number(stock) > 0 &&
        Number(stock) <= 1000000 &&
        /^\d+$/.test(schedule) &&
        Number(schedule) <= 10080 &&
        note.trim().length >= 3
      : decimal(step, 25) && decimal(margin, 99.99, true);
  function submit(event: FormEvent) {
    event.preventDefault();
    if (valid) save.mutate();
  }
  return (
    <Dialog
      open
      onOpenChange={(open) => {
        if (!open && !save.isPending) close();
      }}
      title={rule ? t.editRule : t.newRule}
      description={t.configureHint}
    >
      <form className="live-form" onSubmit={submit}>
        {!rule && (
          <Select
            label={t.fieldKind}
            value={kind}
            onChange={setKind}
            options={Object.entries(t.ruleKinds).map(([value, label]) => ({
              value,
              label,
            }))}
          />
        )}
        {rule?.legacy_mode && <p role="status">{t.legacy}</p>}
        {kind === "stock_low" ? (
          <>
            <Input
              label={t.stockThreshold}
              type="number"
              min="1"
              max="1000000"
              value={stock}
              onChange={(event) => setStock(event.target.value)}
              required
            />
            <Input
              label={t.schedule}
              type="number"
              min="0"
              max="10080"
              value={schedule}
              onChange={(event) => setSchedule(event.target.value)}
              required
            />
            <Input
              label={t.note}
              minLength={3}
              maxLength={2000}
              value={note}
              onChange={(event) => setNote(event.target.value)}
              required
            />
          </>
        ) : (
          <>
            {!rule && (
              <Select
                label={t.provider}
                value={provider}
                onChange={(value) => {
                  setProvider(value);
                  setAccounts("");
                }}
                options={[
                  { value: "wb", label: t.providers.wb },
                  { value: "ozon", label: t.providers.ozon },
                ]}
              />
            )}
            {kind === "price" && (
              <>
                <Input
                  label={t.threshold}
                  inputMode="decimal"
                  value={step}
                  onChange={(event) => setStep(event.target.value)}
                  required
                />
                <p className="small muted">{t.thresholdHint}</p>
              </>
            )}
            {kind === "price" && (
              <Input
                label={t.margin}
                inputMode="decimal"
                value={margin}
                onChange={(event) => setMargin(event.target.value)}
                required
              />
            )}
            <RuleScope
              provider={provider as Provider}
              scope={scope}
              setScope={setScope}
              accounts={accounts}
              setAccounts={setAccounts}
              accountOptions={accountOptions}
            />
            <p className="small muted">{t.scopeHint}</p>
          </>
        )}
        <Switch label={t.enabled} checked={enabled} onChange={setEnabled} />
        <Failure error={save.error} />
        <Button
          variant="primary"
          type="submit"
          disabled={!valid || save.isPending}
        >
          {t.save}
        </Button>
      </form>
    </Dialog>
  );
}

function RuleScope({
  provider,
  scope,
  setScope,
  accounts,
  setAccounts,
  accountOptions,
}: {
  provider: Provider;
  scope: string;
  setScope: (value: string) => void;
  accounts: string;
  setAccounts: (value: string) => void;
  accountOptions: RuleAccount[];
}) {
  const [q, setQ] = useState("");
  const products = useInfiniteQuery({
    queryKey: [...queryKey, "scope", provider, q],
    initialPageParam: undefined as string | undefined,
    queryFn: ({ pageParam, signal }) =>
      result(
        api.GET("/v3/products", {
          params: { query: { provider, q, cursor: pageParam, limit: 50 } },
          signal,
        }),
      ),
    getNextPageParam: (page) => page.next_cursor ?? undefined,
    staleTime: 60_000,
  });
  function toggle(value: string, id: string, checked: boolean) {
    const ids = identifiers(value);
    return (
      checked ? [...new Set([...ids, id])] : ids.filter((item) => item !== id)
    ).join(",");
  }
  const items = products.data?.pages.flatMap((page) => page.items) ?? [];
  return (
    <>
      <fieldset className="autopilot-scope">
        <legend>{t.scope}</legend>
        <Checkbox
          label={t.allProducts}
          showLabel
          checked={!scope}
          onChange={() => setScope("")}
        />
        <Input
          label={t.searchProducts}
          value={q}
          onChange={(event) => setQ(event.target.value)}
        />
        <State query={products} />
        <div className="autopilot-options">
          {items.map((item) => (
            <Checkbox
              key={item.id}
              label={`${item.code} · ${item.name}`}
              showLabel
              checked={identifiers(scope).includes(item.id)}
              onChange={(checked) => setScope(toggle(scope, item.id, checked))}
            />
          ))}
        </div>
        {products.data && !items.length && (
          <p className="muted">{t.noProducts}</p>
        )}
        {!!scope && (
          <small>
            {t.selection}: {identifiers(scope).length}
          </small>
        )}
        {products.hasNextPage && (
          <Button
            type="button"
            disabled={products.isFetchingNextPage}
            onClick={() => void products.fetchNextPage()}
          >
            {t.loadMore}
          </Button>
        )}
      </fieldset>
      <fieldset className="autopilot-scope">
        <legend>{t.accounts}</legend>
        <Checkbox
          label={t.allAccounts}
          showLabel
          checked={!accounts}
          onChange={() => setAccounts("")}
        />
        {accountOptions
          .filter((item) => item.provider === provider)
          .map((item) => (
            <Checkbox
              key={item.id}
              label={`${t.providers[item.provider]} · ${item.label}`}
              showLabel
              checked={identifiers(accounts).includes(item.id)}
              onChange={(checked) =>
                setAccounts(toggle(accounts, item.id, checked))
              }
            />
          ))}
      </fieldset>
    </>
  );
}

function Snapshot({ value }: { value: unknown }) {
  if (value == null) return <Missing />;
  const fields = Object.entries(record(value)).filter(([key]) =>
    Object.hasOwn(t.fields, key),
  );
  return fields.length ? (
    <dl className="autopilot-snapshot">
      {fields.map(([key, entry]) => (
        <div key={key}>
          <dt>{t.fields[key as keyof typeof t.fields]}</dt>
          <dd>
            {key === "price" && Number.isFinite(Number(entry))
              ? money(Number(entry))
              : key === "discount"
                ? `${String(entry)}%`
                : typeof entry === "string" || typeof entry === "number"
                  ? String(entry)
                  : t.missing}
          </dd>
        </div>
      ))}
    </dl>
  ) : (
    <pre className="autopilot-snapshot">{JSON.stringify(value, null, 2)}</pre>
  );
}

function RuleTrial({
  rule,
  canCreate,
  close,
  created,
}: {
  rule: Rule;
  canCreate: boolean;
  close: () => void;
  created: () => void;
}) {
  const client = useQueryClient(),
    [cursor, setCursor] = useState("");
  const trial = useQuery({
    queryKey: [...queryKey, "trial", rule.id, rule.version, cursor],
    queryFn: () =>
      result(
        api.POST("/v3/autopilot/rules/{identity}/trial", {
          params: { path: { identity: rule.id } },
          body: { version: rule.version, cursor },
        }),
      ),
    staleTime: 0,
  });
  const save = useMutation({
    mutationFn: () =>
      result(
        api.POST("/v3/autopilot/rules/{identity}/drafts", {
          params: { path: { identity: rule.id } },
          body: {
            version: rule.version,
            cursor,
            preview_hash: trial.data!.preview_hash,
          },
        }),
      ),
    onSuccess: async (value) => {
      await Promise.all([
        client.invalidateQueries({ queryKey }),
        client.invalidateQueries({ queryKey: ["platform", "actions"] }),
        client.invalidateQueries({ queryKey: ["platform", "myday"] }),
      ]);
      toast.success(
        `${t.generated}: ${value.items.length} ${t.drafts}, ${value.tasks_created} ${t.tasks}`,
      );
      created();
    },
  });
  return (
    <Dialog
      open
      onOpenChange={(open) => {
        if (!open && !save.isPending) close();
      }}
      title={t.trial}
      description={t.trialHint}
    >
      <h3>{rule.name}</h3>
      <State query={trial} />
      {trial.data &&
        (trial.data.items.length ? (
          <div className="stack">
            {trial.data.items.map((item) => (
              <section className="autopilot-candidate" key={item.key}>
                <strong>{item.title}</strong>
                <Badge tone={item.eligible ? "success" : "warning"}>
                  {displayReason(item.reason)}
                </Badge>
                <div className="autopilot-diff">
                  <div>
                    <h4>{t.before}</h4>
                    <Snapshot value={item.before} />
                  </div>
                  <div>
                    <h4>{t.after}</h4>
                    <Snapshot value={item.after} />
                  </div>
                </div>
              </section>
            ))}
          </div>
        ) : (
          <EmptyState title={t.noTrial} reason={t.noTrialReason} />
        ))}
      <Failure error={save.error} />
      <div className="autopilot-actions">
        <Button onClick={() => void trial.refetch()} disabled={save.isPending}>
          {t.refresh}
        </Button>
        {trial.data?.next_cursor && (
          <Button
            disabled={save.isPending}
            onClick={() => setCursor(trial.data!.next_cursor)}
          >
            {t.next}
          </Button>
        )}
        {canCreate && (
          <Button
            variant="primary"
            disabled={
              save.isPending ||
              trial.isFetching ||
              !rule.enabled ||
              !trial.data?.items.some((item) => item.eligible)
            }
            onClick={() => save.mutate()}
          >
            {rule.kind === "stock_low" || rule.kind === "content"
              ? t.createTasks
              : t.createDrafts}
          </Button>
        )}
      </div>
    </Dialog>
  );
}

function Decisions({
  journal,
  rules,
  canDecide,
  canRead,
  select,
}: {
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
          />
        </>
      )}
      {!journal && <SignalTasks select={select} />}
    </>
  );
}

function DecisionList({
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
  journal: boolean;
}) {
  const phone = usePhoneLayout();
  const client = useQueryClient(),
    [selected, setSelected] = useState<string[]>([]),
    [inspect, setInspect] = useState<string | null>(null);
  const [reason, setReason] = useState("");
  const query = useInfiniteQuery({
    queryKey: [...queryKey, "decisions", filters],
    initialPageParam: undefined as string | undefined,
    queryFn: ({ pageParam, signal }) =>
      result(
        api.GET("/v3/autopilot/decisions", {
          params: { query: { ...filters, cursor: pageParam } },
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
  const filtered = useAttentionFilter(query.data?.pages.flatMap((page) => page.items) ?? [], (row) => !!row.attention);
  const items = filtered.rows;
  type Decision = (typeof items)[number];
  const selectionControl = (item: Decision) => !journal && canDecide && item.status === "draft" ? (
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
    <ExplainValue request={countRequest("work_queue", { view: "decisions", record_id: item.id })} attention={item.attention}>
      {t.statuses[item.status]}
    </ExplainValue>
  );
  const phoneColumns: ColumnDef<Decision>[] = [
    {id: "subject", header: t.subject, cell: ({row}) => decisionName(row.original.preview, row.original.subject)},
    {id: "provider", header: t.provider, cell: ({row}) => t.providers[row.original.provider]},
    {id: "kind", header: t.kind, cell: ({row}) => t.kinds[row.original.kind as Kind]},
    {id: "rule", header: t.ruleFilter, cell: ({row}) => rules.find(rule => rule.id === origin(row.original))?.name ?? t.manual},
    {id: "status", header: t.status, cell: ({row}) => statusBadge(row.original)},
  ];
  if (!journal && canDecide) phoneColumns.unshift({id: "select", header: t.select, cell: ({row}) => selectionControl(row.original)});
  const chosen = selectedActions(items, selected);
  const decide = useMutation({
    mutationFn: async (action: "confirm" | "cancel") => {
      const results = await Promise.allSettled(
        chosen.map((item) =>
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
      );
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
      aside={<Button onClick={() => void query.refetch()}>{t.refresh}</Button>}
    >
      <State query={query} />
      <AttentionFilter {...filtered.controls} />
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
              onClick={() => decide.mutate("confirm")}
            >
              {t.confirm}
            </Button>
            <Button
              disabled={!chosen.length || decide.isPending}
              onClick={() => decide.mutate("cancel")}
            >
              {t.cancel}
            </Button>
          </div>
        )}
      {decide.error && <p role="alert">{t.partial}</p>}
      {query.data &&
        (items.length ? (
          phone ? <DataTable defaultVisible={ids => ids.slice(0, 6)} tableId="autopilot.autopilot.1" data={items} columns={phoneColumns} caption={journal ? t.journal : t.queue}
            onOpen={item => setInspect(item.id)} actions={rowActions} /> : <Table
            label={journal ? t.journal : t.queue}
            headings={[
              t.select,
              t.subject,
              t.provider,
              t.kind,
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
                  <td>
                    {rules.find((r) => r.id === origin(item))?.name ?? t.manual}
                  </td>
                  <td>
                    {statusBadge(item)}
                  </td>
                  <td>
                    <Button size="compact" onClick={() => setInspect(item.id)}>
                      {journal ? t.journal : t.open}
                    </Button>
                    <ContextMenuButton />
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
          canDecide={canDecide}
          close={() => setInspect(null)}
        />
      )}
    </Card>
  );
}

function ActionInspector({
  id,
  canDecide,
  close,
}: {
  id: string;
  canDecide: boolean;
  close: () => void;
}) {
  const client = useQueryClient();
  const query = useQuery({
    queryKey: [...queryKey, "journal", id],
    queryFn: ({ signal }) =>
      result(
        api.GET("/v3/autopilot/journal/{identity}", {
          params: { path: { identity: id } },
          signal,
        }),
      ),
    refetchInterval: (q) =>
      ["confirmed", "running"].includes(q.state.data?.item.status ?? "")
        ? 1000
        : false,
  });
  const item = query.data?.item;
  const [reason, setReason] = useState("");
  const decide = useMutation({
    mutationFn: (action: "confirm" | "cancel") =>
      action === "confirm"
        ? decisionResult(
            api.POST("/v3/actions/{identity}/confirm", {
              params: { path: { identity: id } },
              body: { version: item!.version, reason },
            }),
          )
        : decisionResult(
            api.POST("/v3/actions/{identity}/cancel", {
              params: { path: { identity: id } },
              body: { version: item!.version, reason },
            }),
          ),
    onSuccess: async () => {
      await Promise.all([
        client.invalidateQueries({ queryKey }),
        client.invalidateQueries({ queryKey: ["platform", "actions"] }),
        client.invalidateQueries({ queryKey: ["platform", "myday"] }),
      ]);
    },
  });
  return (
    <Inspector
      open
      onOpenChange={(value) => {
        if (!value) close();
      }}
      title={t.journal}
    >
      <State query={query} />
      {item && (
        <div className="stack dashboard-gap">
          <h3>
            {t.providers[item.provider]} · {t.kinds[item.kind]} ·{" "}
            {decisionName(item.preview, item.subject)}
          </h3>
          <Badge>{t.statuses[item.status]}</Badge>
          <DecisionPreview preview={item.preview} subject={item.subject} />
          {Array.isArray(item.preview.validation_errors) &&
            item.preview.validation_errors.length > 0 && (
              <p role="alert">
                {item.preview.validation_errors.map(String).join(" · ")}
              </p>
            )}
          {item.status === "draft" && canDecide && (
            <>
              <p className="muted">{f3.confirmHint}</p>
              <Input
                label={f3.reason}
                value={reason}
                onChange={(e) => setReason(e.target.value)}
              />
              <div className="autopilot-actions">
                <Button
                  variant="primary"
                  disabled={!canConfirm(item) || decide.isPending}
                  onClick={() => decide.mutate("confirm")}
                >
                  {t.confirm}
                </Button>
                <Button
                  disabled={decide.isPending}
                  onClick={() => decide.mutate("cancel")}
                >
                  {t.cancel}
                </Button>
              </div>
            </>
          )}
          <Failure
            error={decide.error instanceof DecisionError ? null : decide.error}
          />
          {decide.error instanceof DecisionError && (
            <p role="alert">{decide.error.message}</p>
          )}
          <dl className="live-facts">
            <div>
              <dt>{t.author}</dt>
              <dd>{String(item.preview.created_by_name ?? f3.actorMissing)}</dd>
            </div>
            <div>
              <dt>{t.approver}</dt>
              <dd>
                {typeof item.preview.confirmed_by_name === "string" ? (
                  item.preview.confirmed_by_name
                ) : (
                  <Missing reason={t.statuses.draft} />
                )}
              </dd>
            </div>
          </dl>
          <section>
            <h4>{t.execution}</h4>
            <p role="status">
              {item.status === "dry_run_ok"
                ? t.dryRun
                : item.error || t.statuses[item.status]}
            </p>
          </section>
          <section>
            <h4>{t.readback}</h4>
            {query.data?.readback ? (
              <Snapshot value={query.data.readback} />
            ) : (
              <p className="muted">
                {query.data?.readback_reason ?? t.noReadback}
              </p>
            )}
          </section>
          <section>
            <h4>{t.timeline}</h4>
            <ol className="autopilot-timeline">
              {query.data?.events.map((event) => (
                <li key={event.id}>
                  <strong>
                    {t.events[event.action as keyof typeof t.events] ??
                      event.action}
                  </strong>
                  <span>{event.actor}</span>
                  <DateValue value={event.created_at} time />
                </li>
              ))}
            </ol>
          </section>
        </div>
      )}
    </Inspector>
  );
}

function SignalTasks({ select }: { select: (item: SearchItem) => void }) {
  const query = useInfiniteQuery({
    queryKey: [...queryKey, "signals"],
    initialPageParam: undefined as string | undefined,
    queryFn: ({ pageParam, signal }) =>
      result(
        api.GET("/v3/autopilot/signals", {
          params: { query: { cursor: pageParam } },
          signal,
        }),
      ),
    getNextPageParam: (last) => last.next_cursor ?? undefined,
    staleTime: 60_000,
  });
  const filtered = useAttentionFilter(query.data?.pages.flatMap((page) => page.items) ?? [], (row) => !!row.attention);
  const items = filtered.rows;
  return (
    <Card title={t.signals}>
      <p className="muted">{t.signalHint}</p>
      <State query={query} />
      <AttentionFilter {...filtered.controls} />
      {query.data &&
        (items.length ? (
          <ul className="live-list">
            {items.map((item) => (
              <li key={item.id}>
                <span>{item.title} <AttentionLabel signal={item.attention} compact /></span>
                <Button
                  size="compact"
                  onClick={() =>
                    select({ kind: "task", id: item.id, title: item.title })
                  }
                >
                  {t.openTask}
                </Button>
              </li>
            ))}
          </ul>
        ) : (
          <p className="muted">{t.noSignals}</p>
        ))}
      {query.hasNextPage && (
        <Button
          onClick={() => void query.fetchNextPage()}
          disabled={query.isFetchingNextPage}
        >
          {t.loadMore}
        </Button>
      )}
    </Card>
  );
}
