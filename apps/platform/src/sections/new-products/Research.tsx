import { AIAvailabilityNotice, useAIAvailability } from "../../ui/AIAvailability";
import { blockTitle, layoutCopy } from "../../experience/layout-copy";
import { AiProgress, aiPhase } from "../../ui/AiProgress";
import { u22 } from "../../i18n/u22";
import { ScreenLayout, ScreenBlock } from "../../experience/ScreenLayout";
import { SectionCard as Card } from "./SectionCard";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../api/client";
import type { components } from "../../api/schema";
import type { Me } from "../../shell/model";
import { result } from "./request";
import {
  Badge,
  Button,
  Input,
  Select,
  EmptyState,
  PageHeader,
} from "../../ui/primitives";
import { State, Failure, Value } from "../../ui/Operations";
import { p22 as t } from "../../i18n/p22";
import {
  rows,
  record,
  str,
  safeLink,
  dateValue,
  type Row,
  type Item,
} from "./model";
import { key } from "./forms";
import { Dialog } from "../../ui/overlays";
import ManualResearch from "./ManualResearch";
import Overview from "./ResearchOverview";
import { n11 } from "../../i18n/n11";
import { ir23 } from "../../i18n/ir23";
import { MarketResearchPanel } from "./MarketResearch";

type Brief = components["schemas"]["Brief"];
const blank: Brief = {
  mode: "opportunities",
  query: "",
  category: "",
  geography: "Россия и ЕАЭС",
  requirements: [],
};
const state = (v: unknown) => t.states[str(v)] ?? str(v);
export default function Research({
  me,
  open,
  newIdea,
}: {
  me: Me;
  open: (item: Item) => void;
  newIdea: () => void;
}) {
  const client = useQueryClient(),
    [brief, setBrief] = useState<Brief>(blank),
    [offset, setOffset] = useState(0),
    [selected, setSelected] = useState("");
  const [builder, setBuilder] = useState(false),
    [manual, setManual] = useState(false);
  const ai = useAIAvailability("supplier_discovery", ir23.discoveryTitle, me.permissions.includes("ideas.write") && builder);
  const [requestKey, setRequestKey] = useState(() => crypto.randomUUID());
  const query = useQuery({
    queryKey: [...key, "discovery", offset],
    queryFn: ({ signal }) =>
      result(
        api.GET("/v3/new-products/discovery", {
          params: { query: { offset } },
          signal,
        }),
      ),
  });
  const detail = useQuery({
    queryKey: [...key, "search", selected],
    enabled: !!selected,
    queryFn: () =>
      result(
        api.GET("/v3/new-products/discovery/searches/{identity}", {
          params: { path: { identity: selected } },
        }),
      ),
    refetchInterval: (q) =>
      ["queued", "running"].includes(str(q.state.data?.status)) ? 1500 : false,
  });
  async function refresh() {
    await client.invalidateQueries({ queryKey: key });
  }
  const start = useMutation({
    mutationFn: (override?: Brief) =>
      result(
        api.POST("/v3/new-products/discovery/searches", {
          body: {
            brief: {
              ...(override ?? brief),
              requirements: ((override ?? brief).requirements ?? [])
                .map((v) => v.trim())
                .filter(Boolean),
            },
            request_key: requestKey,
          },
        }),
      ),
    onSuccess: async (r) => {
      setSelected(str(r.id));
      setRequestKey(crypto.randomUUID());
      await refresh();
    },
  });
  const save = useMutation({
    mutationFn: () =>
      result(
        api.POST("/v3/new-products/discovery/saved", {
          body: {
            brief,
            title: brief.query.slice(0, 200),
            weekly: false,
            request_key: crypto.randomUUID(),
          },
        }),
      ),
    onSuccess: refresh,
  });
  const toggle = useMutation({
    mutationFn: (row: Row) =>
      result(
        api.PATCH("/v3/new-products/discovery/saved/{identity}", {
          params: { path: { identity: str(row.id) } },
          body: { version: Number(row.version), weekly: !row.weekly },
        }),
      ),
    onSuccess: refresh,
  });
  const stop = useMutation({
    mutationFn: () =>
      result(
        api.POST("/v3/new-products/discovery/searches/{identity}/cancel", {
          params: { path: { identity: selected } },
          body: { version: Number(detail.data?.version) },
        }),
      ),
    onSuccess: refresh,
  });
  const write = me.permissions.includes("ideas.write"),
    settings = record(query.data?.settings);
  function update(next: Brief) {
    setBrief(next);
    setRequestKey(crypto.randomUUID());
  }
  return (
    <ScreenLayout
      page="new-products:research"
      className="stack dashboard-gap"
      data-p22-research
    >
      <PageHeader level={2} title={n11.research} subtitle={n11.researchHint} />
      <MarketResearchPanel me={me} open={open} newIdea={newIdea} />
      <section className="u22-how" aria-labelledby="u22-research-how">
        <h3 id="u22-research-how">{ir23.how.title}</h3>
        <ol>
          {ir23.how.steps.map(([title, text]) => (
            <li key={title}>
              <strong>{title}</strong>
              <p className="muted">{text}</p>
            </li>
          ))}
        </ol>
      </section>
      <Overview
        me={me}
        open={open}
        start={(category) => {
          if (!category) return newIdea();
          update({ ...brief, category, query: category });
          setBuilder(true);
        }}
        showSearch={(id) => {
          setSelected(id);
          setBuilder(true);
        }}
      />
      <details
        open={builder}
        onToggle={(e) => setBuilder(e.currentTarget.open)}
      >
        <summary>{ir23.discoveryTitle}</summary>
        {query.data && !settings.configured && (
          <p role="note" className="ir23-warn">{ir23.discoveryOff}</p>
        )}
        <State query={query} />
        {query.data && (
          <>
            {write && (
              <ScreenBlock
                id="details"
                title={blockTitle(t.search, layoutCopy.details)}
              >
                <Card title={t.search}>
                <AIAvailabilityNotice availability={ai} />
                <form
                  className="stack"
                  onSubmit={(e) => {
                    e.preventDefault();
                    if (ai.available) start.mutate();
                  }}
                >
                  <Input
                    label={t.query}
                    required
                    minLength={5}
                    maxLength={1000}
                    value={brief.query}
                    onChange={(e) =>
                      update({ ...brief, query: e.target.value })
                    }
                  />
                  <div className="np-form-grid">
                    <Select
                      label={t.mode}
                      value={brief.mode ?? "opportunities"}
                      onChange={(mode) =>
                        update({ ...brief, mode: mode as Brief["mode"] })
                      }
                      options={[
                        { value: "opportunities", label: t.opportunities },
                        { value: "manufacturers", label: t.manufacturers },
                      ]}
                    />
                    <Input
                      label={t.category}
                      maxLength={100}
                      value={brief.category ?? ""}
                      onChange={(e) =>
                        update({ ...brief, category: e.target.value })
                      }
                    />
                    <Input
                      label={t.geography}
                      required
                      minLength={2}
                      maxLength={200}
                      value={brief.geography ?? ""}
                      onChange={(e) =>
                        update({ ...brief, geography: e.target.value })
                      }
                    />
                  </div>
                  <label className="field">
                    <span>{t.requirements}</span>
                    <textarea
                      value={(brief.requirements ?? []).join("\n")}
                      onChange={(e) =>
                        update({
                          ...brief,
                          requirements: e.target.value.split("\n"),
                        })
                      }
                    />
                  </label>
                  {settings.configured === true && !settings.enabled && (
                    <p className="muted small">{u22.research.disabled}</p>
                  )}
                  <div className="row np-wrap">
                    <Button
                      variant="primary"
                      busy={start.isPending}
                      disabled={
                        start.isPending || !ai.available ||
                        !settings.enabled ||
                        !settings.configured
                      }
                    >
                      {t.start}
                    </Button>
                    <Button
                      type="button"
                        disabled={
                          save.isPending || brief.query.trim().length < 5
                        }
                        onClick={() => save.mutate()}
                    >
                      {t.saveQuery}
                    </Button>
                    <Button type="button" onClick={() => setManual(true)}>
                      {n11.addSource}
                    </Button>
                    <Badge>{settings.enabled ? t.enabled : t.disabled}</Badge>
                  </div>
                  <Failure error={start.error ?? save.error} />
                </form>
              </Card>
              </ScreenBlock>
            )}
            {settings.can_configure === true && (
              <Policy
                key={str(settings.version)}
                settings={settings}
                done={refresh}
              />
            )}
            <ScreenBlock
              id="details-1"
              title={blockTitle(t.saved, layoutCopy.details)}
            >
              <Card title={t.saved}>
              {rows(query.data.saved).map((row) => (
                <div className="np-record" key={str(row.id)}>
                  <Button
                    variant="ghost"
                    onClick={() => update(record(row.brief) as Brief)}
                  >
                    {str(row.title)}
                  </Button>
                  <span>{row.weekly ? t.weekly : t.disabled}</span>
                  {write && (
                    <Button
                      disabled={toggle.isPending}
                      onClick={() => toggle.mutate(row)}
                    >
                      {row.weekly ? t.disable : t.enable}
                    </Button>
                  )}
                </div>
              ))}
              <Failure error={toggle.error} />
            </Card>
            </ScreenBlock>
            <ScreenBlock
              id="details-2"
              title={blockTitle(t.history, layoutCopy.details)}
            >
              <Card title={t.history}>
              {rows(query.data.items).map((row) => (
                <div className="np-record" key={str(row.id)}>
                  <Button
                    variant={selected === row.id ? "secondary" : "ghost"}
                    onClick={() => setSelected(str(row.id))}
                  >
                    {str(record(row.brief).query)}
                  </Button>
                  <span>
                    {u22.research.stages[str(row.status)] ?? state(row.status)} · {dateValue(row.created_at)}
                  </span>
                </div>
              ))}
              {!rows(query.data.items).length && (
                <p className="muted">{t.noSearches}</p>
              )}
              <div className="row">
                <Button
                  disabled={!offset}
                  onClick={() => setOffset(Math.max(0, offset - 25))}
                >
                  {t.previous}
                </Button>
                <Button
                  disabled={!query.data.has_more}
                  onClick={() => setOffset(offset + 25)}
                >
                  {t.next}
                </Button>
              </div>
            </Card>
            </ScreenBlock>
          </>
        )}
        {selected && <State query={detail} />}
        {detail.data && (
          <ScreenBlock
            id="details-3"
            title={blockTitle(
              str(record(detail.data.brief).query),
              layoutCopy.details,
            )}
          >
            <Card title={str(record(detail.data.brief).query)}>
            <div className="u22-stage">
              <strong>
                {u22.research.stage}: {u22.research.stages[str(detail.data.status)] ?? state(detail.data.status)}
              </strong>
              {["queued", "running", "failed"].includes(str(detail.data.status)) ? (
                <AiProgress
                  phase={aiPhase(str(detail.data.status))}
                  since={str(detail.data.created_at, "") || null}
                  label={str(detail.data.status) === "running" ? u22.research.searching : undefined}
                  detail={str(detail.data.progress, "") || undefined}
                  error={str(detail.data.error, "") || str(detail.data.progress, "")}
                  expected={u22.research.typical}
                  onRetry={write && ai.available ? () => start.mutate(record(detail.data.brief) as Brief) : undefined}
                />
              ) : (
                <p role="status">{str(detail.data.progress)}</p>
              )}
              {u22.research.nextStep[str(detail.data.status)] && (
                <p className="muted">{u22.research.nextStep[str(detail.data.status)]}</p>
              )}
            </div>
            {str(detail.data.error, "") && !["failed"].includes(str(detail.data.status)) && (
              <p role="alert">{str(detail.data.error, "")}</p>
            )}
            {write &&
              ["queued", "running"].includes(str(detail.data.status)) && (
                <Button disabled={stop.isPending} onClick={() => stop.mutate()}
                  >
                    {t.stop}
                </Button>
              )}
            <Failure error={stop.error} />
            {!rows(detail.data.candidates).length && (
              <EmptyState title={t.candidates} reason={t.noResults} />
            )}
            {rows(detail.data.candidates).map((candidate) => (
              <Candidate
                key={str(candidate.id) + ":" + str(candidate.version)}
                candidate={candidate}
                mode={str(record(detail.data.brief).mode)}
                me={me}
                done={refresh}
                open={open}
              />
            ))}
            <h3>{t.sources}</h3>
            {rows(detail.data.sources).map((source, i) => (
              <article className="np-record" key={i}>
                {safeLink(source.url) && (
                  <a
                    href={safeLink(source.url)}
                    target="_blank"
                    rel="noreferrer"
                  >
                    {str(source.title)}
                  </a>
                )}
                <p>{str(source.excerpt)}</p>
                <small>{dateValue(source.retrieved_at)}</small>
              </article>
            ))}
          </Card>
          </ScreenBlock>
        )}
      </details>
      <Dialog
        open={manual}
        onOpenChange={setManual}
        title={n11.addSource}
        description={n11.excerpt}
      >
        {manual && (
          <ManualResearch
            brief={brief}
            done={async (id) => {
              setSelected(id);
              setManual(false);
              await refresh();
            }}
          />
        )}
      </Dialog>
    </ScreenLayout>
  );
}
function Policy({
  settings,
  done,
}: {
  settings: Row;
  done: () => Promise<void>;
}) {
  const [enabled, setEnabled] = useState(Boolean(settings.enabled)),
    [runs, setRuns] = useState(str(settings.monthly_runs)),
    [budget, setBudget] = useState(str(settings.monthly_budget)),
    [reserve, setReserve] = useState(str(settings.run_reserve));
  const mutation = useMutation({
    mutationFn: () =>
      result(
        api.PUT("/v3/new-products/discovery/settings", {
          body: {
            version: Number(settings.version),
            enabled,
            monthly_runs: Number(runs),
            monthly_budget: budget,
            run_reserve: reserve,
          },
        }),
      ),
    onSuccess: done,
  });
  return (
    <details>
      <summary>{t.policy}</summary>
      <form
        className="stack"
        onSubmit={(e) => {
          e.preventDefault();
          mutation.mutate();
        }}
      >
        <Select
          label={t.policy}
          value={String(enabled)}
          onChange={(v) => setEnabled(v === "true")}
          options={[
            { value: "true", label: t.enabled },
            { value: "false", label: t.disabled },
          ]}
        />
        <Input
          label={t.monthlyRuns}
          type="number"
          min={1}
          max={10000}
          required
          value={runs}
          onChange={(e) => setRuns(e.target.value)}
        />
        <Input
          label={t.monthlyBudget}
          type="number"
          min="0.0001"
          step="0.0001"
          required
          value={budget}
          onChange={(e) => setBudget(e.target.value)}
        />
        <Input
          label={t.reserve}
          type="number"
          min="0.0001"
          step="0.0001"
          required
          value={reserve}
          onChange={(e) => setReserve(e.target.value)}
        />
        <Failure error={mutation.error} />
        <Button disabled={mutation.isPending}>{t.save}</Button>
      </form>
    </details>
  );
}
function Candidate({
  candidate: c,
  mode,
  me,
  done,
  open,
}: {
  candidate: Row;
  mode: string;
  me: Me;
  done: () => Promise<void>;
  open: (item: Item) => void;
}) {
  const [notes, setNotes] = useState(str(c.notes, "")),
    [assess, setAssess] = useState(false);
  const decision = useMutation({
    mutationFn: (status: "shortlist" | "rejected" | "new") =>
      result(
        api.PATCH("/v3/new-products/discovery/candidates/{identity}", {
          params: { path: { identity: str(c.id) } },
          body: { version: Number(c.version), status, notes },
        }),
      ),
    onSuccess: done,
  });
  return (
    <article className="np-record">
      <h3>{str(c.name)}</h3>
      <Badge>{state(c.status)}</Badge>
      <p>{str(c.summary)}</p>
      {safeLink(c.source_url) && (
        <a href={safeLink(c.source_url)} target="_blank" rel="noreferrer">
          {t.sources}
        </a>
      )}
      {rows(c.facts).map((fact, i) => (
        <blockquote key={i}>
          <strong>{str(fact.value)}</strong>
          <p>{str(fact.excerpt)}</p>
          {safeLink(fact.source_url) && (
            <a
              href={safeLink(fact.source_url)}
              target="_blank"
              rel="noreferrer"
            >
              {t.sources}
            </a>
          )}
        </blockquote>
      ))}
      <ul>
        {(Array.isArray(c.unknowns) ? c.unknowns : []).map((v, i) => (
          <li key={i}>{str(v)}</li>
        ))}
      </ul>
      {me.permissions.includes("ideas.write") && (
        <>
          <Input
            label={t.notes}
            maxLength={4000}
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
          />
          <div className="row np-wrap">
            {(["shortlist", "rejected", "new"] as const).map((v, i) => (
              <Button
                key={v}
                disabled={
                  decision.isPending ||
                  (v === "rejected" && notes.trim().length < 3)
                }
                onClick={() => decision.mutate(v)}
              >
                {[t.shortlist, t.reject, t.restore][i]}
              </Button>
            ))}
            {mode === "opportunities" &&
              (me.permissions.includes("finance.read") ||
                me.permissions.includes("suppliers.write")) &&
              !c.idea_id && (
                <Button onClick={() => setAssess((v) => !v)}>
                  {t.assessment}
                </Button>
              )}
            {Boolean(c.idea_id) && (
              <Button
                onClick={() =>
                  open({
                    id: str(c.idea_id),
                    kind: "idea",
                    title: str(c.name),
                    stage: "draft",
                    version: 1,
                    updated_at: new Date().toISOString(),
                  })
                }
              >
                {t.openIdea}
              </Button>
            )}
          </div>
          <Failure error={decision.error} />
        </>
      )}
      {assess && <Assessment candidate={c} done={done} />}
    </article>
  );
}
function Assessment({
  candidate: c,
  done,
}: {
  candidate: Row;
  done: () => Promise<void>;
}) {
  const [price, setPrice] = useState(""),
    [cost, setCost] = useState(""),
    [fees, setFees] = useState(""),
    [source, setSource] = useState(""),
    [title, setTitle] = useState(str(c.name)),
    [concept, setConcept] = useState(str(c.summary)),
    [unit, setUnit] = useState(""),
    [channel, setChannel] = useState("wb");
  const [preview, setPreview] = useState<Row>(),
    [saved, setSaved] = useState<Row>();
  const [requestKey] = useState(() => crypto.randomUUID());
  const inputs = {
    name: t.assessment,
    channel: channel as "wb" | "ozon" | "ym",
    unit,
    price,
    cost,
    fees_pct: fees,
    source_ref: source,
    demand_evidence: "",
    source_checked: false,
  };
  const calculate = useMutation({
    mutationFn: () =>
      result(
        api.POST(
          "/v3/new-products/discovery/candidates/{identity}/assessment-preview",
          { params: { path: { identity: str(c.id) } }, body: { inputs } },
        ),
      ),
    onSuccess: setPreview,
  });
  const save = useMutation({
    mutationFn: () =>
      result(
        api.POST(
          "/v3/new-products/discovery/candidates/{identity}/assessments",
          {
            params: { path: { identity: str(c.id) } },
            body: {
              inputs,
              version: Number(c.version),
              preview_hash: str(preview?.preview_hash),
              request_key: requestKey,
            },
          },
        ),
      ),
    onSuccess: setSaved,
  });
  const promote = useMutation({
    mutationFn: () =>
      result(
        api.POST("/v3/new-products/discovery/candidates/{identity}/idea", {
          params: { path: { identity: str(c.id) } },
          body: {
            version: Number(saved?.version),
            assessment_id: str(saved?.id),
            title,
            concept,
          },
        }),
      ),
    onSuccess: done,
  });
  function changed() {
    setPreview(undefined);
    setSaved(undefined);
  }
  return (
    <form
      className="stack"
      onSubmit={(e) => {
        e.preventDefault();
        calculate.mutate();
      }}
    >
      <fieldset
        disabled={save.isPending || !!saved || promote.isPending}
        className="np-form-grid"
      >
        {[
          [t.price, price, setPrice],
          [t.cost, cost, setCost],
          [t.fees, fees, setFees],
        ].map(([label, value, set]) => (
          <Input
            key={String(label)}
            label={String(label)}
            type="number"
            min={label === t.price ? "0.01" : "0"}
            max={label === t.fees ? 100 : undefined}
            step="0.01"
            required
            value={String(value)}
            onChange={(e) => {
              (set as (v: string) => void)(e.target.value);
              changed();
            }}
          />
        ))}
        <Input
          label={t.unit}
          required
          minLength={3}
          maxLength={100}
          value={unit}
          onChange={(e) => {
            setUnit(e.target.value);
            changed();
          }}
        />
        <Input
          label={t.basis}
          required
          minLength={3}
          maxLength={1000}
          value={source}
          onChange={(e) => {
            setSource(e.target.value);
            changed();
          }}
        />
        <Select
          label={t.channel}
          value={channel}
          onChange={(v) => {
            setChannel(v);
            changed();
          }}
          options={["wb", "ozon", "ym"].map((value) => ({
            value,
            label: value.toUpperCase(),
          }))}
        />
      </fieldset>
      <p className="muted">{t.missingCosts}</p>
      {!saved && <Button disabled={calculate.isPending}>{t.calculate}</Button>}
      {preview && (
        <>
          <p>
            {t.contribution}:{" "}
            <Value value={record(preview.result).contribution} currency /> ·{" "}
            {t.investment}:{" "}
            <Value value={record(preview.result).investment} currency />
          </p>
          {!saved && (
            <Button
              type="button"
              disabled={save.isPending}
              onClick={() => save.mutate()}
            >
              {t.saveAssessment}
            </Button>
          )}
        </>
      )}
      {saved && (
        <>
          <Input
            label={t.title}
            required
            minLength={3}
            maxLength={200}
            value={title}
            onChange={(e) => setTitle(e.target.value)}
          />
          <Input
            label={t.concept}
            required
            minLength={3}
            maxLength={4000}
            value={concept}
            onChange={(e) => setConcept(e.target.value)}
          />
          <Button
            type="button"
            disabled={
              promote.isPending ||
              title.trim().length < 3 ||
              concept.trim().length < 3
            }
            onClick={() => promote.mutate()}
          >
            {t.toIdea}
          </Button>
        </>
      )}
      <Failure error={calculate.error ?? save.error ?? promote.error} />
    </form>
  );
}
