import { effectiveRoles } from "../../shell/model";
import { AiProgress, aiPhase } from "../../ui/AiProgress";
import { u22 } from "../../i18n/u22";
import { useEffect, useRef, useState } from "react";
import {
  useMutation,
  useQueries,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import {
  ArrowRight,
  Check,
  ImagePlus,
  ShieldCheck,
  Sparkles,
} from "lucide-react";
import { api } from "../../api/client";
import { type Me } from "../../shell/model";
import { result } from "./request";
import { QueryState } from "../../shell/Screens";
import {
  Badge,
  Button,
  Card,
  Checkbox,
  EmptyState,
  Input,
  MarketplaceTag,
  Select,
} from "../../ui/primitives";
import { Tabs } from "../../ui/ContentTabs";
import { Photo } from "../products/shared";
import { money } from "../../lib/format";
import { date } from "../../lib/format";
import Actions, { ActionDetail } from "./Actions";
import { useExperience } from "../../experience/context";
import { f } from "./copy";
import { photoCopy } from '../editor/photo-copy';
import { photoHref } from '../editor/photo-image';
import {
  differences,
  attributeText,
  initial,
  marketName,
  mergeAI,
  move,
  providers,
  restore,
  statusName,
  type Form,
  type Job,
  type Product,
  type Provider,
  type Validation,
} from "./model";
import "./factory.css";
import { ProductDrop } from "../../ui/DragDrop";
import { PageHeader } from "../../ui/primitives";
import { SearchSelect } from "../../ui/SearchSelect";
import { readable } from "../../i18n/readable";

export default function Factory({ me }: { me: Me }) {
  const [tab, setTab] = useState(() => {
    const params = new URLSearchParams(location.search);
    return params.get("tab") === "queue"
      ? "queue"
      : params.get("tab") === "wizard" || params.has("sku")
        ? "wizard"
        : "queue";
  });
  const experience = useExperience();
  const [action, setAction] = useState(
    new URLSearchParams(location.search).get("action"),
  );
  const [q, setQ] = useState("");
  const [sku, setSku] = useState(
    () => new URLSearchParams(location.search).get("sku") ?? "",
  );
  const canConfirm =
    effectiveRoles(me).some((r) =>
      ["head", "admin", "marketplace_manager"].includes(r),
    ) && me.permissions.includes("mp_actions.write");
  const products = useQuery({
    queryKey: ["platform", "factory", "products", q],
    enabled: tab === "wizard",
    queryFn: ({ signal }) =>
      result(
        api.GET("/v3/factory/products", {
          params: { query: { q, limit: 100 } },
          signal,
        }),
      ),
    staleTime: 60_000,
  });
  const detail = useQuery({
    queryKey: ["platform", "factory", "product", sku],
    enabled: !!sku,
    queryFn: () =>
      result(
        api.GET("/v3/factory/products/{sku}", { params: { path: { sku } } }),
      ),
    staleTime: 60_000,
  });
  const [requestedStep, setRequestedStep] = useState(
    () => Number(new URLSearchParams(location.search).get("step") || 1) - 1,
  );
  function select(value: string, step = 0) {
    if (experience) {
      const params = new URLSearchParams({
        tab: "wizard",
        step: String(step + 1),
      });
      if (value) params.set("sku", value);
      experience.go(`/factory?${params}`);
    } else {
      setSku(value);
      setTab("wizard");
      setRequestedStep(step);
    }
  }
  return (
    <div className="stack dashboard-gap p10-factory">
      {tab !== "queue" && <PageHeader title={f.title} subtitle={f.subtitle} />}
      {tab !== "queue" && <ProductDrop accept={select} />}
      <Tabs
        value={tab}
        onChange={(value) => {
          if (experience) experience.go(`/factory?tab=${value}`);
          else setTab(value);
        }}
        label={f.view}
        items={[
          { value: "wizard", label: f.wizard },
          { value: "queue", label: f.queue },
        ]}
      />
      {action && (
        <ActionDetail
          id={action}
          canConfirm={canConfirm}
          close={() => setAction(null)}
          open={setAction}
        />
      )}
      {tab === "queue" ? (
        <Actions canConfirm={canConfirm} select={select} />
      ) : (
        <>
          <div className="p10-product-picker">
            <SearchSelect
              search={q}
              onSearch={setQ}
              label={f.product}
              value={sku || "none"}
              onChange={(v) => {
                if (v !== "none") select(v);
              }}
              options={[
                ...(products.data?.items ?? []).map((p) => ({
                  value: p.id,
                  label: `${p.code} · ${p.name}`,
                })),
                ...(!q &&
                detail.data &&
                !products.data?.items.some((p) => p.id === sku)
                  ? [
                      {
                        value: sku,
                        label: `${detail.data.code} · ${detail.data.name}`,
                      },
                    ]
                  : []),
              ]}
            />
          </div>
          <QueryState
            pending={products.isPending || (!!sku && detail.isPending)}
            error={products.error || detail.error}
            retry={() => {
              void products.refetch();
              if (sku) void detail.refetch();
            }}
          />
          {!sku &&
            products.data &&
            (products.data.items.length ? (
              <section aria-label={f.chooseProduct}>
                <h2>{f.chooseProduct}</h2>
                <div className="factory-new-products">
                  {products.data.items.slice(0, 12).map((product) => (
                    <button
                      type="button"
                      key={product.id}
                      onClick={() => select(product.id)}
                    >
                      <Photo product={product} />
                      <strong title={product.name}>{product.name}</strong>
                      <span className="small muted">{product.code}</span>
                    </button>
                  ))}
                </div>
              </section>
            ) : (
              <EmptyState
                title={f.chooseProduct}
                reason={products.data.reason ?? f.subtitle}
              />
            ))}
          {detail.data && (
            <details>
              <summary>{f.sourceFacts}</summary>
              <dl className="live-facts">
                {Object.entries(detail.data.source_facts ?? {}).map(
                  ([label, value]) => (
                    <div key={label}>
                      <dt>{readable(label, f.sourceFacts)}</dt>
                      <dd>{value}</dd>
                    </div>
                  ),
                )}
              </dl>
            </details>
          )}
          {detail.data && (
            <Wizard
              key={`${detail.data.id}:${requestedStep}`}
              initialStep={requestedStep}
              product={detail.data}
              me={me}
              canConfirm={canConfirm}
              select={select}
            />
          )}
        </>
      )}
    </div>
  );
}

function Wizard({
  product,
  me,
  canConfirm,
  select,
  initialStep = 0,
}: {
  product: Product;
  me: Me;
  canConfirm: boolean;
  select: (sku: string) => void;
  initialStep?: number;
}) {
  const client = useQueryClient();
  const storageKey = `p10a:${me.id}:${product.id}`;
  const [saved] = useState(() => {
    try {
      return restore(sessionStorage.getItem(storageKey), product);
    } catch {
      return restore(null, product);
    }
  });
  const [forms, setForms] = useState(saved.forms);
  const [dirty, setDirty] = useState(saved.dirty);
  const [selected, setSelected] = useState<Provider[]>(saved.selected);
  const currentFormState = JSON.stringify({ forms, selected });
  const currentFormRef = useRef(currentFormState);
  currentFormRef.current = currentFormState;
  const [provider, setProvider] = useState<Provider>(() => {
    const requested = new URLSearchParams(location.search).get(
      "provider",
    ) as Provider;
    return providers.includes(requested)
      ? requested
      : (saved.selected[0] ?? "wb");
  });
  const [step, setStep] = useState(() => Math.max(0, Math.min(4, initialStep)));
  const [categorySearch, setCategorySearch] = useState("");
  const [checked, setChecked] = useState(false);
  const [validations, setValidations] = useState<
    Partial<Record<Provider, Validation>>
  >({});
  const [job, setJob] = useState<{
    job: Job;
    provider: Provider;
    category: string;
  } | null>(null);
  const form = forms[provider];
  const exports = useQuery({
    queryKey: ["platform", "editor", "media", product.id],
    queryFn: () =>
      result(
        api.GET("/v3/editor/media/{sku_id}", {
          params: { path: { sku_id: product.id } },
        }),
      ),
    staleTime: 0,
  });
  const canWrite =
    me.permissions.includes("content.write") &&
    me.permissions.includes("mp_actions.write");
  const valid =
    selected.length > 0 && selected.every((p) => validations[p]?.valid);
  useEffect(() => {
    try {
      sessionStorage.setItem(
        storageKey,
        JSON.stringify({ forms, dirty, selected }),
      );
    } catch {
      /* Storage can be unavailable in a private browser. */
    }
  }, [storageKey, forms, dirty, selected]);
  function patch(value: Partial<Form>, fields = Object.keys(value)) {
    setForms((old) => ({ ...old, [provider]: { ...old[provider], ...value } }));
    setDirty((old) => ({
      ...old,
      [provider]: {
        ...old[provider],
        ...Object.fromEntries(fields.map((k) => [k, true])),
      },
    }));
    setValidations({});
    setChecked(false);
    prepare.reset();
    batch.reset();
  }
  const categories = useQuery({
    queryKey: ["platform", "factory", "categories", provider, categorySearch],
    queryFn: () =>
      result(
        api.GET("/v3/factory/categories", {
          params: { query: { provider, q: categorySearch } },
        }),
      ),
    staleTime: 60_000,
  });
  const categoryQueries = useQueries({
    queries: providers.map((p) => ({
      queryKey: ["platform", "factory", "category", p, forms[p].category_id],
      enabled: Boolean(forms[p].category_id) && selected.includes(p),
      queryFn: () =>
        result(
          api.GET("/v3/factory/categories/{category_id}", {
            params: {
              path: { category_id: forms[p].category_id },
              query: { provider: p },
            },
          }),
        ),
      staleTime: 60_000,
    })),
  });
  const category = categoryQueries[providers.indexOf(provider)];
  const [aiStarted, setAiStarted] = useState<number | null>(null);
  const ai = useMutation({
    mutationFn: async (categoryOnly: boolean) => {
      const target = { provider, category: form.category_id };
      const value = await result(
        api.POST(
          categoryOnly
            ? "/v3/factory/products/{sku}/category"
            : "/v3/factory/products/{sku}/content",
          {
            params: { path: { sku: product.id } },
            body: {
              provider,
              category_id: form.category_id,
              request_key: crypto.randomUUID(),
            },
          },
        ),
      );
      return { job: value, ...target };
    },
    onSuccess: (value) => {
      setJob(value);
      setAiStarted(Date.now());
    },
  });
  const status = useQuery({
    queryKey: ["platform", "factory", "job", job?.job.id],
    enabled: Boolean(job),
    queryFn: () =>
      result(
        api.GET("/v3/factory/jobs/{job_id}", {
          params: { path: { job_id: job!.job.id } },
        }),
      ),
    refetchInterval: (query) =>
      ["queued", "running"].includes(query.state.data?.status ?? "queued")
        ? 2000
        : false,
  });
  const latest = status.data ?? job?.job;
  const check = useMutation({
    mutationFn: async () => {
      const snapshot = currentFormRef.current;
      const rows = await Promise.all(
        selected.map(
          async (p) =>
            [
              p,
              await result(
                api.POST("/v3/factory/products/{sku}/validate", {
                  params: { path: { sku: product.id } },
                  body: forms[p],
                }),
              ),
            ] as const,
        ),
      );
      if (snapshot !== currentFormRef.current) throw new Error(f.invalid);
      setValidations(Object.fromEntries(rows));
      return rows;
    },
  });
  const prepare = useMutation({
    mutationFn: async () => {
      // Revalidate against current local snapshots before sending any draft.
      const rows = await check.mutateAsync();
      if (!rows.every(([, v]) => v.valid && v.draft))
        throw new Error(f.invalid);
      const items = rows.flatMap(([, v]) => [
        v.draft!,
        ...(v.media_draft ? [v.media_draft] : []),
      ]);
      return result(api.POST("/v3/actions", { body: { items } }));
    },
    onSuccess: () => {
      sessionStorage.removeItem(storageKey);
      void client.invalidateQueries({
        queryKey: ["platform", "factory", "queue"],
      });
    },
  });
  const batch = useMutation({
    mutationFn: () =>
      result(
        api.POST("/v3/actions/batches/{batch_id}/confirm", {
          params: { path: { batch_id: prepare.data!.batch_id! } },
          body: {
            versions: Object.fromEntries(
              prepare.data!.items.map((a) => [a.id, a.version]),
            ),
          },
        }),
      ),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ["platform", "factory"] });
    },
  });
  const pending =
    ai.isPending || (latest && ["queued", "running"].includes(latest.status));
  const errors = validations[provider]?.errors ?? [];
  const hint = (field: string) =>
    errors
      .filter((e) => e.field === field)
      .map((e) => e.message)
      .join(" · ") || undefined;
  const chooseCategory = (id: string) => {
    patch({ category_id: id, attributes: {} });
    setJob(null);
  };
  function apply() {
    if (
      !latest?.result ||
      !job ||
      job.provider !== provider ||
      job.category !== (form.category_id ?? "")
    )
      return;
    if (latest.task_code === "card_category") {
      if (
        !dirty[provider]?.category_id &&
        typeof latest.result.category_id === "string"
      )
        chooseCategory(latest.result.category_id);
    } else {
      setForms((old) => ({
        ...old,
        [provider]: mergeAI(
          old[provider],
          latest.result!,
          dirty[provider] ?? {},
        ),
      }));
      setValidations({});
      setChecked(false);
    }
    setJob(null);
  }
  return (
    <>
      <section className="factory-heading">
        <div>
          <span className="eyebrow">{f.eyebrow}</span>
          <h2>{product.name}</h2>
          <p>{f.subtitle}</p>
        </div>
        <Badge tone="info">
          {step + 1} / {f.steps.length}
        </Badge>
      </section>
      <ol className="factory-steps">
        {f.steps.map((label, i) => (
          <li key={label} aria-current={step === i ? "step" : undefined}>
            <button
              disabled={i > step + 1 || (i === 4 && (!valid || !checked))}
              onClick={() => setStep(i)}
            >
              <span>{i < step ? <Check size={16} /> : i + 1}</span>
              {label}
            </button>
          </li>
        ))}
      </ol>
      <div className="factory-workbench">
        <Card title={f.steps[step]}>
          <div className="stack">
            {step === 0 && (
              <>
                <div className="factory-selected">
                  <Photo product={product} large />
                  <div>
                    <span className="eyebrow">{product.code}</span>
                    <h3>{product.name}</h3>
                    <div className="inline">
                      {product.listings.map((l) => (
                        <MarketplaceTag
                          key={`${l.provider}:${l.external_id}`}
                          market={l.provider}
                        />
                      ))}
                    </div>
                  </div>
                </div>
                <div className="inline">
                  {providers.map((p) => (
                    <Checkbox
                      key={p}
                      label={marketName(p)}
                      checked={selected.includes(p)}
                      onChange={(v) => {
                        const next = providers.filter((m) =>
                          m === p ? v : selected.includes(m),
                        );
                        setSelected(next);
                        if (!next.includes(provider) && next[0])
                          setProvider(next[0]);
                        setValidations({});
                        setChecked(false);
                        prepare.reset();
                        batch.reset();
                      }}
                    />
                  ))}
                </div>
                <div className="field-note">
                  <ShieldCheck size={20} />
                  <p>{f.designer}</p>
                </div>
                <p className="small muted">{f.saved}</p>
              </>
            )}
            {step > 0 && selected.length > 0 && (
              <Tabs
                value={provider}
                onChange={(p) => {
                  setProvider(p as Provider);
                  setCategorySearch("");
                }}
                label={f.market}
                items={selected.map((p) => ({
                  value: p,
                  label: marketName(p),
                }))}
              />
            )}
            {step === 1 && (
              <>
                <div className="row-between">
                  <Badge>{form.mode === "update" ? f.update : f.create}</Badge>
                  {form.mode === "update" && (
                    <span className="small muted">
                      {f.offer}: {form.external_id}
                    </span>
                  )}
                </div>
                {product.listings.filter((l) => l.provider === provider)
                  .length > 1 && (
                  <Select
                    label={f.offer}
                    value={form.external_id ?? "none"}
                    options={product.listings
                      .filter((l) => l.provider === provider)
                      .map((l) => ({
                        value: l.external_id,
                        label: `${l.article} · ${l.external_id}`,
                      }))}
                    onChange={(v) => {
                      const listing = product.listings.find(
                        (l) => l.provider === provider && l.external_id === v,
                      )!;
                      patch(structuredClone(listing.form));
                      setJob(null);
                    }}
                  />
                )}
                {product.listings.some(
                  (l) =>
                    l.provider === provider &&
                    l.external_id === form.external_id &&
                    !l.loaded,
                ) && <p role="alert">{f.noSnapshot}</p>}
                <Input
                  label={f.categorySearch}
                  value={categorySearch}
                  onChange={(e) => setCategorySearch(e.target.value)}
                />
                <Select
                  label={f.category}
                  value={form.category_id || "none"}
                  onChange={(v) => chooseCategory(v === "none" ? "" : v)}
                  options={[
                    { value: "none", label: f.choose },
                    ...(categories.data?.items ?? []).map((c) => ({
                      value: c.id,
                      label: c.name,
                    })),
                    ...(form.category_id &&
                    !categories.data?.items.some(
                      (c) => c.id === form.category_id,
                    )
                      ? [
                          {
                            value: form.category_id,
                            label: category.data?.name ?? form.category_id,
                          },
                        ]
                      : []),
                  ]}
                />
                <Input
                  label={f.categoryId}
                  value={form.category_id ?? ""}
                  onChange={(e) => chooseCategory(e.target.value)}
                  hint={hint("category_id") || "Скопируйте идентификатор категории этой площадки. От него зависит список обязательных атрибутов."}
                />
                {(!category.data?.complete || categories.data?.reason) && (
                  <p className="p10-warning" role="status">
                    {category.data?.reason ??
                      categories.data?.reason ??
                      f.missing}
                  </p>
                )}
                {category.data?.source === "fixture" && (
                  <Badge tone="warning">{f.fixture}</Badge>
                )}
                <QueryState
                  pending={categories.isPending || category.isFetching}
                  error={categories.error || category.error}
                  retry={() => {
                    void categories.refetch();
                    void category.refetch();
                  }}
                />
                <Input
                  label={f.titleField}
                  value={form.title ?? ""}
                  aria-invalid={!!hint("title")}
                  hint={hint("title")}
                  onChange={(e) => patch({ title: e.target.value })}
                />
                <label className="field">
                  <span>{f.description}</span>
                  <textarea
                    rows={5}
                    value={form.description ?? ""}
                    aria-invalid={!!hint("description")}
                    onChange={(e) => patch({ description: e.target.value })}
                  />
                  {hint("description") && <small>{hint("description")}</small>}
                </label>
                <Input
                  label={f.brand}
                  value={form.brand ?? ""}
                  hint={hint("brand")}
                  onChange={(e) => patch({ brand: e.target.value })}
                />
                <div className="attribute-grid">
                  {category.data?.attributes.map((a) => (
                    <div key={a.id}>
                      {a.dictionary ? (
                        <>
                          <Select
                            label={`${a.name}${a.required ? " *" : ""}`}
                            value={form.attributes?.[a.id] || "none"}
                            onChange={(value) =>
                              patch(
                                {
                                  attributes: {
                                    ...form.attributes,
                                    [a.id]: value === "none" ? "" : value,
                                  },
                                },
                                [`attributes.${a.id}`],
                              )
                            }
                            options={[
                              { value: "none", label: f.choose },
                              ...a.values.map((v) => ({
                                value: v.id,
                                label: v.value,
                              })),
                            ]}
                          />
                          {hint(`attributes.${a.id}`) && (
                            <small role="alert">
                              {hint(`attributes.${a.id}`)}
                            </small>
                          )}
                        </>
                      ) : (
                        <Input
                          label={`${a.name}${a.required ? " *" : ""}`}
                          value={form.attributes?.[a.id] ?? ""}
                          type={
                            ["integer", "numeric", "decimal"].includes(a.type)
                              ? "number"
                              : "text"
                          }
                          hint={hint(`attributes.${a.id}`)}
                          aria-invalid={!!hint(`attributes.${a.id}`)}
                          onChange={(e) =>
                            patch(
                              {
                                attributes: {
                                  ...form.attributes,
                                  [a.id]: e.target.value,
                                },
                              },
                              [`attributes.${a.id}`],
                            )
                          }
                        />
                      )}
                    </div>
                  ))}
                </div>
                <div className="attribute-grid">
                  {(
                    [
                      ["length_cm", f.length],
                      ["width_cm", f.width],
                      ["height_cm", f.height],
                      ["weight_g", f.weight],
                      ...(provider === "ozon" ? [["price", f.price]] : []),
                    ] as [
                      (
                        | "length_cm"
                        | "width_cm"
                        | "height_cm"
                        | "weight_g"
                        | "price"
                      ),
                      string,
                    ][]
                  ).map(([key, label]) => (
                    <Input
                      key={key}
                      label={label}
                      type="number"
                      min="0.01"
                      step="any"
                      value={form[key] ?? ""}
                      hint={hint(key === "price" ? "price" : "dimensions")}
                      onChange={(e) =>
                        patch({
                          [key]: e.target.value === "" ? null : e.target.value,
                        })
                      }
                    />
                  ))}
                </div>
                <div className="inline">
                  <Button
                    icon={<Sparkles size={16} />}
                    busy={!!pending && job?.job.task_code === "card_category"}
                    disabled={!canWrite || !!pending}
                    onClick={() => ai.mutate(true)}
                  >
                    {f.aiCategory}
                  </Button>
                  <Button
                    icon={<Sparkles size={16} />}
                    busy={!!pending && job?.job.task_code !== "card_category"}
                    disabled={
                      !canWrite || !!pending || !category.data?.complete
                    }
                    onClick={() => ai.mutate(false)}
                  >
                    {f.ai}
                  </Button>
                </div>
                <p className="small muted">{f.aiHint}</p>
                {ai.isPending && <AiProgress phase="starting" />}
                {latest && (
                  <div className="stack">
                    <AiProgress
                      phase={aiPhase(latest.status)}
                      compact={latest.status === "done"}
                      since={aiStarted}
                      label={statusName(latest.status)}
                      error={latest.error}
                      expected={u22.ai.typical}
                      onRetry={canWrite ? () => ai.mutate(latest.task_code === "card_category") : undefined}
                    />
                    {latest.result && (
                      <>
                        <p>
                          {String(
                            latest.result.reason ?? latest.result.title ?? "",
                          )}
                        </p>
                        {Array.isArray(latest.result.missing) &&
                          latest.result.missing.length > 0 && (
                            <p>
                              {f.aiMissing}: {latest.result.missing.join(" · ")}
                            </p>
                          )}
                        <Button
                          disabled={
                            job?.provider !== provider ||
                            job?.category !== (form.category_id ?? "") ||
                            (latest.task_code === "card_category" &&
                              !!dirty[provider]?.category_id)
                          }
                          onClick={apply}
                        >
                          {f.apply}
                        </Button>
                      </>
                    )}
                  </div>
                )}
                {(ai.error || status.error) && (
                  <p role="alert">{(ai.error || status.error)?.message}</p>
                )}
              </>
            )}
            {step === 2 && (
              <>
                <div className="factory-photo-board">
                  <Photo
                    product={{
                      name: product.name,
                      photo_url: form.photos?.[0]?.url ?? product.photo_url,
                    }}
                    large
                  />
                  <div>
                    <ImagePlus size={28} />
                    <h3>{f.photos}</h3>
                    <p>{f.media[provider]}</p>
                    {form.photos?.some(
                      (p) => !p.width || !p.height || !p.bytes,
                    ) && <p className="small muted">{f.unknownPhoto}</p>}
                    <Button asChild>
                      <a
                        href={`/editor?${new URLSearchParams({ sku: product.id, return: `/factory?${new URLSearchParams({ sku: product.id, step: "3" })}` })}`}
                      >
                        {f.editor}
                      </a>
                    </Button>
                    <Button asChild><a href={photoHref(product.id)}>{photoCopy.open}</a></Button>
                  </div>
                </div>
                <p className="small muted">{f.photoHint}</p>
                <PhotoOrder
                  form={form}
                  product={product}
                  change={(photos) => patch({ photos })}
                />
                <section aria-label={f.exports} className="stack">
                  <h3>{f.exports}</h3>
                  <QueryState
                    pending={exports.isPending}
                    error={exports.error}
                    retry={() => void exports.refetch()}
                  />
                  {exports.data?.length === 0 && (
                    <p className="small muted">{f.noExports}</p>
                  )}
                  {exports.data?.map((asset) => (
                    <div key={asset.id} className="p10-export">
                      <Photo
                        product={{
                          name: asset.name,
                          photo_url: asset.image_url,
                        }}
                      />
                      <div>
                        <strong>{asset.name}</strong>
                        <p className="small muted">
                          {asset.width} × {asset.height} px ·{" "}
                          {(asset.bytes / 1_000_000).toLocaleString("ru-RU", {
                            maximumFractionDigits: 2,
                          })}{" "}
                          {f.mb} ·{" "}
                          {asset.format
                            ? marketName(
                                asset.format.startsWith("ozon")
                                  ? "ozon"
                                  : asset.format,
                              )
                            : f.noData}{" "}
                          · {asset.encoding?.toUpperCase()} ·{" "}
                          {asset.created_at ? date(asset.created_at) : f.noData}
                        </p>
                      </div>
                      <Button
                        disabled={form.photos?.some(
                          (p) => p.url === asset.image_url,
                        )}
                        onClick={() =>
                          patch({
                            photos: [
                              ...(form.photos ?? []),
                              {
                                url: asset.image_url,
                                width: asset.width,
                                height: asset.height,
                                bytes: asset.bytes,
                              },
                            ],
                          })
                        }
                      >
                        {f.addPhoto}
                      </Button>
                    </div>
                  ))}
                  {!!exports.data?.length && (
                    <p className="p10-warning">
                      {exports.data?.[0]?.publication_enabled
                        ? f.publicationPending
                        : f.publication}
                    </p>
                  )}
                </section>
                {hint("photos") && <p role="alert">{hint("photos")}</p>}
              </>
            )}
            {step === 3 && (
              <>
                <Button
                  disabled={!canWrite || check.isPending}
                  onClick={() => check.mutate()}
                >
                  {check.isPending ? f.wait : f.validate}
                </Button>
                <div className="validation-list">
                  {selected.map((p) => (
                    <div key={p}>
                      <div className="row-between">
                        <MarketplaceTag market={p} />
                        <Badge
                          tone={validations[p]?.valid ? "success" : "warning"}
                        >
                          {validations[p]?.valid ? f.valid : f.invalid}
                        </Badge>
                      </div>
                      {validations[p]?.errors.map((e, i) => (
                        <p className="p10-error" key={`${e.field}:${i}`}>
                          <a
                            href="#"
                            onClick={(event) => {
                              event.preventDefault();
                              setProvider(p);
                              setStep(e.field === "photos" ? 2 : 1);
                            }}
                          >
                            {e.message}
                          </a>
                        </p>
                      ))}
                      {validations[p]?.warnings.map((w) => (
                        <p className="small muted" key={w}>
                          {w}
                        </p>
                      ))}
                    </div>
                  ))}
                </div>
                <Checkbox
                  label={f.reviewed}
                  checked={checked}
                  onChange={setChecked}
                />
                <p className="small muted">{f.dry}</p>
              </>
            )}
            {step === 4 && (
              <>
                <h3>
                  {f.diff} · {marketName(provider)}
                </h3>
                <div className="p10-diff-head">
                  <strong>{f.before}</strong>
                  <strong>{f.after}</strong>
                </div>
                {differences(
                  product.listings.find(
                    (l) =>
                      l.provider === provider &&
                      l.external_id === form.external_id,
                  )?.form,
                  form,
                  category.data,
                ).map((row) => (
                  <div className="p10-diff-row" key={row.label}>
                    <span className="small muted">{row.label}</span>
                    <div className="p10-diff">
                      <p>{row.before}</p>
                      <p>{row.after}</p>
                    </div>
                  </div>
                ))}
                <Button
                  variant="primary"
                  disabled={
                    !canWrite ||
                    !valid ||
                    !checked ||
                    prepare.isPending ||
                    !!prepare.data
                  }
                  onClick={() => prepare.mutate()}
                >
                  {f.prepare}
                </Button>
                <p className="small muted">{f.designer}</p>
                {prepare.data && (
                  <>
                    <p role="status">{f.prepared}</p>
                    {prepare.data.batch_id && (
                      <Button
                        disabled={
                          !canConfirm ||
                          batch.isPending ||
                          batch.isSuccess ||
                          prepare.data.items.some(
                            (item) => item.preview.publication_blocked === true,
                          )
                        }
                        onClick={() => batch.mutate()}
                      >
                        {f.confirmBatch}
                      </Button>
                    )}
                    <Actions
                      canConfirm={canConfirm}
                      select={select}
                      created={prepare.data.items}
                    />
                  </>
                )}
                <p className="small muted">{f.moderation}</p>
              </>
            )}
            {[check.error, prepare.error, batch.error]
              .filter(Boolean)
              .map((e, i) => (
                <p key={i} role="alert">
                  {e!.message}
                </p>
              ))}
            <div className="row-between factory-navigation">
              <Button
                disabled={step === 0}
                onClick={() => setStep((s) => s - 1)}
              >
                {f.back}
              </Button>
              {step < 4 && (
                <Button
                  variant="primary"
                  disabled={
                    !selected.length || (step === 3 && (!valid || !checked))
                  }
                  onClick={() => setStep((s) => s + 1)}
                >
                  {f.next}
                  <ArrowRight size={16} />
                </Button>
              )}
            </div>
          </div>
        </Card>
        <Card className="factory-guide" title={f.product}>
          <Photo product={product} large />
          <span className="eyebrow">{product.code}</span>
          <h3>{product.name}</h3>
          <div className="stack">
            <Badge tone={product.photos.length ? "success" : "warning"}>
              {product.photos.length ? f.photos : f.noPhotos}
            </Badge>
            <Badge tone="info">{selected.length} / 3</Badge>
            <p>{f.dry}</p>
            <Button
              onClick={() => {
                sessionStorage.removeItem(storageKey);
                setForms(
                  Object.fromEntries(
                    providers.map((p) => [p, initial(product, p)]),
                  ) as Record<Provider, Form>,
                );
                setDirty({} as typeof dirty);
                setValidations({});
                setChecked(false);
                setJob(null);
                setStep(0);
                prepare.reset();
              }}
            >
              {f.reset}
            </Button>
          </div>
        </Card>
      </div>
      <section>
        <div className="section-heading">
          <h2>{f.preview}</h2>
          <span className="small muted">{f.source}</span>
        </div>
        <div className="market-previews">
          {selected.map((p) => (
            <Card className="market-preview" key={p}>
              <div className="row-between">
                <MarketplaceTag market={p} />
                <Badge tone={validations[p]?.valid ? "success" : "warning"}>
                  {validations[p]?.valid ? f.valid : f.invalid}
                </Badge>
              </div>
              <Photo
                product={{
                  name: forms[p].title || product.name,
                  photo_url: forms[p].photos?.[0]?.url ?? null,
                }}
                large
              />
              <h3 title={forms[p].title}>{forms[p].title}</h3>
              <strong>
                {forms[p].price ? (
                  money(Number(forms[p].price))
                ) : (
                  <span title={f.priceMissing}>—</span>
                )}
              </strong>
              <p title={forms[p].description}>{forms[p].description || "—"}</p>
              <dl>
                {Object.entries(forms[p].attributes ?? {})
                  .filter(([key]) =>
                    categoryQueries[providers.indexOf(p)].data?.attributes.some(
                      (a) => a.id === key,
                    ),
                  )
                  .slice(0, 4)
                  .map(([key, value]) => (
                    <div key={key}>
                      <dt>
                        {
                          categoryQueries[
                            providers.indexOf(p)
                          ].data?.attributes.find((a) => a.id === key)?.name
                        }
                      </dt>
                      <dd>
                        {attributeText(
                          categoryQueries[providers.indexOf(p)].data,
                          key,
                          value,
                        ) || "—"}
                      </dd>
                    </div>
                  ))}
              </dl>
            </Card>
          ))}
        </div>
      </section>
    </>
  );
}

function PhotoOrder({
  form,
  product,
  change,
}: {
  form: Form;
  product: Product;
  change: (photos: Form["photos"]) => void;
}) {
  const [drag, setDrag] = useState<number | null>(null);
  const photos = form.photos ?? [];
  return (
    <div className="stack">
      <ol className="p10-photos">
        {photos.map((p, i) => (
          <li
            key={p.url}
            draggable
            onDragStart={() => setDrag(i)}
            onDragOver={(e) => e.preventDefault()}
            onDrop={(e) => {
              e.preventDefault();
              if (drag !== null) change(move(photos, drag, i));
              setDrag(null);
            }}
          >
            <Photo
              product={{ name: `${f.photo} ${i + 1}`, photo_url: p.url }}
            />
            <span>{i + 1}</span>
            <Button
              aria-label={`${f.earlier} ${i + 1}`}
              disabled={!i}
              onClick={() => change(move(photos, i, i - 1))}
            >
              ↑
            </Button>
            <Button
              aria-label={`${f.later} ${i + 1}`}
              disabled={i === photos.length - 1}
              onClick={() => change(move(photos, i, i + 1))}
            >
              ↓
            </Button>
            <Button
              aria-label={`${f.removePhoto} ${i + 1}`}
              onClick={() => change(photos.filter((_, index) => index !== i))}
            >
              ×
            </Button>
          </li>
        ))}
      </ol>
      {product.photos
        .filter((p) => !photos.some((photo) => photo.url === p.url))
        .map((p, i) => (
          <Button key={p.url} onClick={() => change([...photos, p])}>
            {f.addPhoto} {i + 1}
          </Button>
        ))}
    </div>
  );
}
