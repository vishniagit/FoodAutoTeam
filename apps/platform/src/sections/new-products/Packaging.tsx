import { AIAvailabilityNotice, useAIAvailability } from "../../ui/AIAvailability";
import { effectiveRoles } from "../../shell/model";
import { AiProgress, aiPhase } from "../../ui/AiProgress";
import { u22 } from "../../i18n/u22";
import { layoutCopy } from "../../experience/layout-copy";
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
import {
  State,
  Failure,
  record,
  rows,
  text,
  type Row,
} from "../../ui/Operations";
import { saveBlob } from "../../ui/Attachments";
import { p22 as t } from "../../i18n/p22";
import { key } from "./forms";
import "./new-products.css";
import PackagingReferences from "./PackagingReferences";
import PackagingGallery from "./PackagingGallery";
import { dateValue } from "./model";
import { designActions } from "./research-model";
import { n11 } from "../../i18n/n11";
type Brief = components["schemas"]["BriefInput"];
const status = (value: unknown) => t.states[text(value)] ?? text(value);
export default function Packaging({ me, skuId }: { me: Me; skuId?: string }) {
  const [sku, setSku] = useState(skuId ?? ""),
    [q, setQ] = useState("");
  const products = useQuery({
    queryKey: [...key, "packaging-products", q],
    enabled: !skuId && me.permissions.includes("design.read"),
    queryFn: () =>
      result(
        api.GET("/v3/factory/products", {
          params: { query: { q, limit: 100 } },
        }),
      ),
  });
  if (!me.permissions.includes("design.read")) return null;
  return (
    <ScreenLayout page="new-products:packaging">
      <ScreenBlock id="content" title={layoutCopy.content}>
        <div className="stack dashboard-gap" data-p22-packaging>
      {!skuId && (
        <PageHeader
          level={2}
          title="Подготовка макета"
          subtitle={n11.packagingHint}
        />
      )}
      {!skuId && (
        <div className="np-form-grid">
          <Input
            label={n11.productSearch}
            value={q}
            onChange={(e) => setQ(e.target.value)}
          />
          <Select
            label={n11.productChoice}
            value={sku}
            onChange={setSku}
            options={[
              { value: "", label: t.sku },
              ...(products.data?.items ?? []).map((p) => ({
                value: p.id,
                label: p.code + " · " + p.name,
              })),
            ]}
          />
          <State query={products} />
        </div>
      )}
      {sku ? (
        <Studio key={sku} sku={sku} me={me} />
      ) : (
        <EmptyState
          title={
            products.data?.items.length === 0
              ? n11.noProducts
              : n11.packagingEmpty
          }
          reason={
            products.data?.items.length === 0
              ? n11.noProductsReason
              : n11.packagingEmptyReason
          }
        />
      )}
    </div>
      </ScreenBlock>
    </ScreenLayout>
  );
}
function Studio({ sku, me }: { sku: string; me: Me }) {
  const client = useQueryClient();
  const source = useQuery({
    queryKey: [...key, "packaging-source", sku],
    queryFn: () =>
      result(
        api.GET("/v3/packaging/source/{sku_id}", {
          params: { path: { sku_id: sku } },
        }),
      ),
  });
  const available = useQuery({
    queryKey: [...key, "packaging-status"],
    queryFn: () => result(api.GET("/v3/packaging/ai/status")),
  });
  const [request, setRequest] = useState(""),
    [historyOffset, setHistoryOffset] = useState(0);
  const history = useQuery({
    queryKey: [...key, "packaging-history", sku, historyOffset],
    queryFn: () =>
      result(
        api.GET("/v3/packaging/ai/history", {
          params: { query: { sku_id: sku, offset: historyOffset } },
        }),
      ),
  });
  const requests = useQuery({
    queryKey: [...key, "packaging-requests", sku],
    enabled: available.data?.codex_available === true,
    queryFn: () =>
      result(
        api.GET("/v3/packaging/ai/codex/requests", {
          params: { query: { sku_id: sku } },
        }),
      ),
  });
  const job = useQuery({
    queryKey: [...key, "packaging-job", request],
    enabled: !!request,
    queryFn: () =>
      result(
        api.GET("/v3/packaging/ai/codex/requests/{request_id}", {
          params: { path: { request_id: request } },
        }),
      ),
    refetchInterval: (q) =>
      q.state.data?.status === "waiting_for_codex" &&
      record(q.state.data?.run).state !== "failed"
        ? 2000
        : false,
  });
  const [form, setForm] = useState<Partial<Brief>>({
      packaging: "pouch",
      style: "natural",
      deliverable: "mockup",
      variants: 1,
      width_mm: 120,
      height_mm: 200,
      instructions: "",
      audience: "",
      palette: "",
      material: "",
      front_text: "",
    }),
    [brief, setBrief] = useState<Row>(),
    [requestId, setRequestId] = useState(() => crypto.randomUUID());
  const [references, setReferences] = useState<string[]>([]);
  const [step, setStep] = useState(0),
    [includeRequired, setIncludeRequired] = useState(true);
  const facts = record(source.data?.food),
    product = record(source.data?.sku);
  const requiredText = [
    facts.ingredients ? `${n11.ingredients}: ${text(facts.ingredients)}` : "",
    product.ean ? `${n11.barcode}: ${text(product.ean)}` : "",
    n11.markingValue,
  ]
    .filter(Boolean)
    .join("\n");
  const body: Brief = {
    mode: "create",
    packaging: "pouch",
    style: "natural",
    audience: "",
    palette: "",
    material: "",
    preserve: "",
    variants: 1,
    deliverable: "mockup",
    width_mm: 120,
    height_mm: 200,
    card_kind: "hero",
    front_text: "",
    custom_prompt: "",
    keep_brand_logo: false,
    ...form,
    sku_id: sku,
    sku_version: Number(record(source.data?.sku).version),
    source_asset_ids: references,
    instructions: [form.instructions, includeRequired ? requiredText : ""]
      .filter(Boolean)
      .join("\n"),
  };
  const preview = useMutation({
    mutationFn: () => result(api.POST("/v3/packaging/ai/brief", { body })),
    onSuccess: (value) => {
      setBrief(value);
      setStep(2);
    },
  });
  const generate = useMutation({
    mutationFn: () =>
      result(
        api.POST("/v3/packaging/ai/codex/requests", {
          body: { ...body, request_id: requestId },
        }),
      ),
    onSuccess: async (r) => {
      setRequest(text(r.request_id));
      await client.invalidateQueries({ queryKey: key });
    },
  });
  const run = useMutation({
    mutationFn: () =>
      result(
        api.POST("/v3/packaging/ai/codex/requests/{request_id}/run", {
          params: { path: { request_id: request } },
        }),
      ),
    onSuccess: async () => {
      await job.refetch();
    },
  });
  const canWrite = me.permissions.includes("design.write");
  const ai = useAIAvailability("card_images", t.generate, canWrite && available.data?.codex_available === true);
  function update(next: Partial<Brief>) {
    setForm({ ...form, ...next, custom_prompt: "" });
    setBrief(undefined);
    setRequestId(crypto.randomUUID());
  }
  const projects = [
    ...rows(history.data?.items),
    ...rows(job.data?.projects),
  ].filter((row, i, all) => all.findIndex((v) => v.id === row.id) === i);
  return (
    <>
      <nav className="row np-wrap" aria-label={n11.packagingHint}>
        {[n11.brief, n11.required, n11.previewStep].map((label, i) => (
          <Button
            key={label}
            aria-pressed={step === i}
            disabled={i === 2 && !brief}
            onClick={() => setStep(i)}
          >
            {label}
          </Button>
        ))}
      </nav>
      <State query={source} />
      <State query={available} />
      {source.data && (
        <div id="n11-brief">
          <Card title={n11.brief}>
            <form
              className="stack"
              onSubmit={(e) => {
                e.preventDefault();
                if (step === 0) setStep(1);
                else preview.mutate();
              }}
            >
              <p>{text(record(source.data.sku).name)}</p>
              <fieldset
                className="np-form-grid"
                hidden={step !== 0}
                disabled={!canWrite || generate.isPending || step !== 0}
              >
                <Select
                  label={t.generationMode}
                  value={form.mode ?? "create"}
                  onChange={(mode) => update({ mode: mode as Brief["mode"] })}
                  options={[
                    { value: "create", label: t.createDesign },
                    { value: "refine", label: t.refine },
                  ]}
                />
                <Input
                  label={t.preserve}
                  placeholder={t.preserveExample}
                  maxLength={240}
                  value={form.preserve ?? ""}
                  onChange={(event) => update({ preserve: event.target.value })}
                />
                <Select
                  label={t.pack}
                  value={form.packaging ?? "pouch"}
                  onChange={(v) =>
                    update({ packaging: v as Brief["packaging"] })
                  }
                  options={(
                    ["pouch", "box", "jar", "bottle", "label"] as const
                  ).map((value) => ({ value, label: t[value] }))}
                />
                <Select
                  label={t.style}
                  value={form.style ?? "natural"}
                  onChange={(v) => update({ style: v as Brief["style"] })}
                  options={(
                    ["natural", "minimal", "premium", "bright"] as const
                  ).map((value) => ({ value, label: t[value] }))}
                />
                <Select
                  label={t.deliverable}
                  value={form.deliverable ?? "mockup"}
                  onChange={(v) =>
                    update({ deliverable: v as Brief["deliverable"] })
                  }
                  options={(["mockup", "artwork"] as const).map((value) => ({
                    value,
                    label: t[value],
                  }))}
                />
                {(["width_mm", "height_mm", "variants"] as const).map(
                  (field, i) => (
                    <Input
                      key={field}
                      label={[t.width, t.height, t.variants][i]}
                      type="number"
                      min={i === 2 ? 1 : 40}
                      max={i === 0 ? 400 : i === 1 ? 500 : 3}
                      required
                      value={String(form[field])}
                      onChange={(e) =>
                        update({ [field]: Number(e.target.value) })
                      }
                    />
                  ),
                )}
                {(
                  ["audience", "palette", "material", "front_text"] as const
                ).map((field, i) => (
                  <Input
                    key={field}
                    label={[t.audience, t.palette, t.material, t.front][i]}
                    maxLength={[160, 120, 80, 300][i]}
                    value={form[field] ?? ""}
                    onChange={(e) => update({ [field]: e.target.value })}
                  />
                ))}
                <label className="field">
                  <span>{t.instructions}</span>
                  <textarea
                    maxLength={1600}
                    value={form.instructions ?? ""}
                    onChange={(e) => update({ instructions: e.target.value })}
                  />
                </label>
              </fieldset>
              {step === 1 && (
                <section className="stack">
                  <h3>{n11.required}</h3>
                  <dl className="n11-metrics">
                    <div>
                      <dt>{n11.ingredients}</dt>
                      <dd>{text(facts.ingredients, n11.absent)}</dd>
                    </div>
                    <div>
                      <dt>{n11.barcode}</dt>
                      <dd>{text(product.ean, n11.absent)}</dd>
                    </div>
                    <div>
                      <dt>{n11.marking}</dt>
                      <dd>{n11.markingValue}</dd>
                    </div>
                  </dl>
                  <p className="muted">{n11.requiredHint}</p>
                  <label className="row">
                    <input
                      type="checkbox"
                      checked={includeRequired}
                      disabled={!canWrite}
                      onChange={(e) => {
                        setIncludeRequired(e.target.checked);
                        setForm({ ...form, custom_prompt: "" });
                        setBrief(undefined);
                        setRequestId(crypto.randomUUID());
                      }}
                    />
                    {n11.includeRequired}
                  </label>
                  <PackagingReferences
                    sku={sku}
                    me={me}
                    onFilesChanged={() => {
                      setBrief(undefined);
                      setRequestId(crypto.randomUUID());
                    }}
                    selected={references}
                    change={(ids) => {
                      setReferences(ids);
                      setForm({ ...form, custom_prompt: "" });
                      setBrief(undefined);
                      setRequestId(crypto.randomUUID());
                    }}
                  />
                </section>
              )}
              <Button disabled={preview.isPending || !canWrite}>
                {step === 0 ? n11.required : t.buildBrief}
              </Button>
              {brief && step === 2 && (
                <>
                  <label className="field">
                    <span>{t.brief}</span>
                    <textarea
                      rows={8}
                      maxLength={3000}
                      value={form.custom_prompt || text(brief.prompt)}
                      onChange={(event) => {
                        setForm({ ...form, custom_prompt: event.target.value });
                        setBrief({ ...brief, prompt: event.target.value });
                        setRequestId(crypto.randomUUID());
                      }}
                    />
                  </label>
                  {(Array.isArray(brief.warnings) ? brief.warnings : []).map(
                    (v, i) => (
                      <p key={i}>{text(v)}</p>
                    ),
                  )}
                  <Button
                    type="button"
                    variant="primary"
                    busy={generate.isPending}
                    disabled={
                      generate.isPending || !available.data?.codex_available || !ai.available
                    }
                    onClick={() => generate.mutate()}
                  >
                    {t.generate}
                  </Button>
                </>
              )}
              <AIAvailabilityNotice availability={ai} />
              {available.data && !available.data.codex_available && (
                <p className="muted">
                  {effectiveRoles(me).includes("admin")
                    ? t.codexUnavailable
                    : n11.generatorAdmin}
                </p>
              )}
              <Failure error={preview.error ?? generate.error} />
            </form>
          </Card>
        </div>
      )}
      <State query={history} />
      {rows(requests.data?.items).map((r) => (
        <Button
          className="n11-request"
          key={text(r.request_id)}
          onClick={() => {
            setRequest(text(r.request_id));
            setForm(record(r.input) as Partial<Brief>);
            setReferences(
              Array.isArray(record(r.input).source_asset_ids)
                ? (record(r.input).source_asset_ids as string[])
                : [],
            );
            setBrief({ prompt: r.prompt });
            setRequestId(
              text(
                r.request_id,
              ) as `${string}-${string}-${string}-${string}-${string}`,
            );
          }}
        >
          {status(r.status)} ·{" "}
          {text(record(r.input).instructions, t.brief).slice(0, 120)}
        </Button>
      ))}
      {request && (
        <>
          <State query={job} />
          {job.data &&
            (job.data.status === "waiting_for_codex" ? (
              <AiProgress
                phase={record(job.data.run).state === "failed" ? "error" : (aiPhase(text(record(job.data.run).state, "")) ?? "queued")}
                since={typeof record(job.data.run).started_at === "number" ? Number(record(job.data.run).started_at) * 1000 : null}
                label={record(job.data.run).state === "running" ? u22.ai.packaging : undefined}
                error={text(record(job.data.run).error, "")}
                expected={u22.ai.typicalImages}
                onRetry={run.isPending || !ai.available ? undefined : () => run.mutate()}
              />
            ) : (
              <p role="status">
                {status(job.data.status)} · {status(record(job.data.run).state)}{" "}
                {text(record(job.data.run).error, "")}
              </p>
            ))}
          <Failure error={run.error} />
        </>
      )}
      <PackagingGallery
        items={projects}
        start={() => {
          setStep(0);
          document
            .getElementById("n11-brief")
            ?.scrollIntoView({ block: "start" });
        }}
        render={(project, close) => (
          <Project
            key={text(project.id) + ":" + text(project.version)}
            project={project}
            me={me}
            refine={() => {
              setForm({ ...form, mode: "refine", instructions: "" });
              setReferences([text(project.result_asset_id)]);
              setBrief(undefined);
              setRequestId(crypto.randomUUID());
              setStep(0);
              close();
              document
                .getElementById("n11-brief")
                ?.scrollIntoView({ block: "start" });
            }}
          />
        )}
      />
      <div className="row">
        <Button
          disabled={!historyOffset}
          onClick={() => setHistoryOffset(Math.max(0, historyOffset - 6))}
        >
          {t.previous}
        </Button>
        <Button
          disabled={!history.data?.has_more}
          onClick={() => setHistoryOffset(historyOffset + 6)}
        >
          {t.next}
        </Button>
      </div>
      {source.data && <Labels source={source.data} me={me} />}
    </>
  );
}
function Project({
  project: p,
  me,
  refine,
}: {
  project: Row;
  me: Me;
  refine: () => void;
}) {
  const client = useQueryClient(),
    [comment, setComment] = useState("");
  const mutation = useMutation({
    mutationFn: (action: "submit" | "approve" | "reject") =>
      result(
        api.PATCH("/v3/packaging/design/projects/{project_id}", {
          params: { path: { project_id: text(p.id) } },
          body: { version: Number(p.version), action, comment },
        }),
      ),
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: key });
    },
  });
  const download = useMutation({
    mutationFn: async () => {
      const blob = await result(
        api.GET("/v3/packaging/ai/projects/{project_id}/package", {
          params: { path: { project_id: text(p.id) } },
          parseAs: "blob",
        }),
      );
      saveBlob(blob, "packaging-" + text(p.id) + ".zip");
    },
  });
  return (
    <Card title={text(p.title)}>
      <img
        className="np-packaging-image"
        src={
          "/api/v3/packaging/design/assets/" +
          encodeURIComponent(text(p.result_asset_id)) +
          "/image"
        }
        alt={text(p.title)}
      />
      <Badge>{n11.states[text(p.status)] ?? status(p.status)}</Badge>
      <p className="muted">
        {n11.author}: {text(p.creator, n11.unknownAuthor)} · {n11.version}{" "}
        {text(p.version)}
      </p>
      <Input
        label={n11.comment}
        value={comment}
        maxLength={2000}
        onChange={(e) => setComment(e.target.value)}
      />
      <div className="row np-wrap">
        {designActions(text(p.status), me.permissions, me.roles).map(
          (action) => (
            <Button
              key={action}
              disabled={
                mutation.isPending || (action === "reject" && !comment.trim())
              }
              onClick={() => mutation.mutate(action)}
            >
              {n11[action]}
            </Button>
          ),
        )}
      </div>
      <h3>{n11.history}</h3>
      {rows(p.history).length ? (
        <ol className="np-history">
          {rows(p.history).map((event) => (
            <li key={text(event.version)}>
              <strong>
                {n11.actions[text(event.action)] ?? text(event.action)}
              </strong>
              <span>
                {text(event.actor, n11.unknownAuthor)} · {dateValue(event.at)} ·{" "}
                {n11.version} {text(event.version)}
              </span>
              <p>{text(event.comment, "")}</p>
            </li>
          ))}
        </ol>
      ) : (
        <p className="muted">{n11.noDecisions}</p>
      )}
      {me.permissions.includes("design.write") && (
        <Button onClick={refine}>{n11.refine}</Button>
      )}
      <p className="muted">{t.printNote}</p>
      <Button disabled={download.isPending} onClick={() => download.mutate()}>
        {t.package}
      </Button>
      <Failure error={mutation.error ?? download.error} />
    </Card>
  );
}
function Labels({ source, me }: { source: Row; me: Me }) {
  const client = useQueryClient(),
    sku = record(source.sku),
    food = record(source.food),
    [title, setTitle] = useState(text(sku.name)),
    [width, setWidth] = useState("200"),
    [height, setHeight] = useState("300");
  const query = useQuery({
    queryKey: [...key, "packaging-labels", sku.id],
    queryFn: () => result(api.GET("/v3/packaging/labels")),
  });
  const create = useMutation({
    mutationFn: () =>
      result(
        api.POST("/v3/packaging/labels", {
          body: {
            sku_id: text(sku.id),
            sku_version: Number(sku.version),
            food_version: Number(food.version),
            title,
            width_mm: Number(width),
            height_mm: Number(height),
          },
        }),
      ),
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: key });
    },
  });
  const approve = useMutation({
    mutationFn: (row: Row) =>
      result(
        api.POST("/v3/packaging/labels/{identity}/approve", {
          params: { path: { identity: text(row.id) } },
          body: { version: Number(row.version) },
        }),
      ),
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: key });
    },
  });
  const download = useMutation({
    mutationFn: async (row: Row) => {
      const blob = await result(
        api.GET("/v3/packaging/labels/{identity}/svg", {
          params: {
            path: { identity: text(row.id) },
            query: { approved: row.status === "approved" },
          },
          parseAs: "blob",
        }),
      );
      saveBlob(blob, "label-" + text(row.id) + ".svg");
    },
  });
  return (
    <Card title={t.label}>
      <State query={query} />
      {!food.technical_complete && (
        <p className="muted">{t.sourceIncomplete}</p>
      )}
      {me.permissions.includes("design.write") && (
        <form
          className="stack"
          onSubmit={(e) => {
            e.preventDefault();
            create.mutate();
          }}
        >
          <Input
            label={t.title}
            required
            minLength={3}
            maxLength={200}
            value={title}
            onChange={(e) => setTitle(e.target.value)}
          />
          <div className="np-form-grid">
            <Input
              label={t.width}
              required
              type="number"
              min={80}
              max={300}
              value={width}
              onChange={(e) => setWidth(e.target.value)}
            />
            <Input
              label={t.height}
              required
              type="number"
              min={60}
              max={400}
              value={height}
              onChange={(e) => setHeight(e.target.value)}
            />
          </div>
          <Button disabled={create.isPending}>{t.labelCreate}</Button>
        </form>
      )}
      {query.data
        ?.filter((row) => row.sku_id === sku.id)
        .map((row) => (
          <div className="np-record" key={text(row.id)}>
            <strong>{text(row.title)}</strong>
            <Badge>{status(row.effective_status)}</Badge>
            <div className="row np-wrap">
              {row.current === true && (
                <Button
                  disabled={download.isPending}
                  onClick={() => download.mutate(row)}
                >
                  {t.labelFile}
                </Button>
              )}
              {row.current === true &&
                row.status === "draft" &&
                food.technical_complete === true &&
                effectiveRoles(me).some((r) => ["head", "admin"].includes(r)) && (
                  <Button
                    disabled={approve.isPending}
                    onClick={() => approve.mutate(row)}
                  >
                    {t.labelApprove}
                  </Button>
                )}
            </div>
          </div>
        ))}
      <Failure error={create.error ?? approve.error ?? download.error} />
    </Card>
  );
}
