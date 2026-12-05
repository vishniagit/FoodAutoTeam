import { AIAvailabilityNotice, useAIAvailability } from "../../ui/AIAvailability";
import { useState, type FormEvent } from "react";
import { u22 } from "../../i18n/u22";
import { ir23 } from "../../i18n/ir23";
import { ideaItem } from "./market-model";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import type { paths } from "../../api/schema";
import { api } from "../../api/client";

import { State as QueryState, result } from "./request";
import { Button, Checkbox, Input, Select } from "../../ui/primitives";
import { Dialog } from "../../ui/overlays";
import PeriodPicker from "../../ui/PeriodPicker";
import { type Detail, type Item, type Row, rows, str, num, status } from "./model";
import { t } from "./copy";
export type Mode =
  | "idea"
  | "dossier"
  | "edit"
  | "sample"
  | "rfq"
  | "quote"
  | "launch"
  | "economy"
  | "basis"
  | "schedule"
  | "batch";
export const key = ["platform", "new-products"];
type DossierBody =
  paths["/v3/new-products/dossiers/{identity}"]["put"]["requestBody"]["content"]["application/json"];
export default function Forms({
  mode,
  detail,
  close,
  onCreated,
}: {
  mode: Mode;
  detail?: Detail;
  close: () => void;
  /** IR23: a new idea opens in the inspector, where its market research runs. */
  onCreated?: (item: Item) => void;
}) {
  const d = detail?.data ?? {};
  const options = useQuery({
    queryKey: [...key, "options"],
    queryFn: () => result(api.GET("/v3/new-products/options")),
  });
  const products = rows(options.data?.data.products),
    suppliers = rows(options.data?.data.suppliers);
  const [sku, setSku] = useState(detail?.item.sku_id ?? "");
  const [supplier, setSupplier] = useState(str(d.supplier_id, ""));
  const [due, setDue] = useState(str(d.due_on, ""));
  const [basisKind, setBasisKind] = useState("packaging");
  const [confirmed, setConfirmed] = useState(false);
  const [order, setOrder] = useState(str(d.order_id, ""));
  const [channel, setChannel] = useState("WB");
  const availability = useAIAvailability("idea_market_research", ir23.title, mode === "idea");
  const [researchNow, setResearchNow] = useState(true);
  const client = useQueryClient();
  const [requestKey] = useState(() => crypto.randomUUID());
  const mutation = useMutation({
    mutationFn: async (form: FormData) => {
      const text = (k: string) => String(form.get(k) ?? "").trim();
      const number = (k: string) => Number(text(k));
      const identity = detail?.item.id ?? "";
      const selected = products.find((p) => p.id === sku);
      const vendor = suppliers.find((p) => p.id === supplier);
      const dossier: DossierBody = {
        version: detail?.item.version ?? 1,
        title: text("title") || str(d.title, ""),
        owner: text("owner") || str(d.owner, ""),
        specification: text("specification") || str(d.specification, ""),
        sku_id: sku || null,
        supplier_id: supplier || null,
        order_id: order || null,
        due_on: due || null,
        budget: d.budget as string | null | undefined,
        economics: rows(d.economics).map((row) => ({
          channel: str(row.channel) as "WB" | "Ozon" | "B2B",
          price: str(row.price),
          cost: str(row.cost),
          fees_pct: str(row.fees_pct),
          logistics: str(row.logistics),
          ad_pct: str(row.ad_pct),
          returns_unit: str(row.returns_unit),
          tax_unit: str(row.tax_unit),
          min_margin_pct: str(row.min_margin_pct),
          source_note: str(row.source_note),
        })),
      };
      switch (mode) {
        case "basis":
          return result(
            api.POST("/v3/new-products/dossiers/{identity}/production-basis", {
              params: { path: { identity } },
              body: {
                version: detail!.item.version,
                kind: basisKind as "packaging" | "contract",
                mode: "manual",
                context_hash: str(d.context_hash),
                request_key: requestKey,
                source_note: text("source"),
                document_ref: text("documentRef"),
                document_version: text("documentVersion"),
                decided_by: text("decidedBy"),
                observed_on: due,
                confirmed,
              },
            }),
          );
        case "schedule":
        case "batch":
          return result(
            api.POST("/v3/new-products/dossiers/{identity}/milestones", {
              params: { path: { identity } },
              body: {
                version: detail!.item.version,
                kind: mode,
                source_note: text("source"),
                scheduled_on: mode === "schedule" ? due : null,
              },
            }),
          );

        case "idea":
          return result(
            api.POST("/v3/new-products/ideas", {
              body: {
                title: text("title"),
                concept: text("concept"),
                price: text("price"),
                cost: text("cost"),
                request_id: requestKey,
                fees_pct: text("fees"),
                min_margin_pct: text("margin"),
                components: {},
                category: text("category"),
                audience: text("audience"),
              },
            }),
          );
        case "dossier": {
          const { version: _, ...body } = dossier;
          void _;
          return result(
            api.POST("/v3/new-products/dossiers", {
              body: { ...body, request_key: requestKey },
            }),
          );
        }
        case "edit":
          return result(
            api.PUT("/v3/new-products/dossiers/{identity}", {
              params: { path: { identity } },
              body: dossier,
            }),
          );
        case "economy":
          return result(
            api.PUT("/v3/new-products/dossiers/{identity}", {
              params: { path: { identity } },
              body: {
                ...dossier,
                economics: [
                  ...(dossier.economics ?? []).filter(
                    (c) => c.channel !== channel,
                  ),
                  {
                    channel: channel as "WB" | "Ozon" | "B2B",
                    price: text("price"),
                    cost: text("cost"),
                    fees_pct: text("fees"),
                    logistics: text("logistics"),
                    ad_pct: text("ads"),
                    returns_unit: text("returns"),
                    tax_unit: text("tax"),
                    min_margin_pct: text("margin"),
                    source_note: text("source"),
                  },
                ],
              },
            }),
          );
        case "sample":
          return result(
            api.POST("/v3/new-products/samples", {
              body: {
                sku_id: sku,
                supplier_id: supplier,
                quantity: number("quantity"),
                criteria: text("criteria").split("\n").filter(Boolean),
                due_on: due,
                note: text("note"),
                request_key: requestKey,
              },
            }),
          );
        case "rfq":
          return result(
            api.POST("/v3/new-products/rfqs", {
              body: {
                sku_id: sku,
                supplier_id: supplier,
                sku_version: num(selected?.version),
                supplier_version: num(vendor?.version),
                quantity: number("quantity"),
                deadline_at: due + "T18:00:00+03:00",
                conditions: text("conditions"),
                conditions_source: text("source"),
                idempotency_key: requestKey,
              },
            }),
          );
        case "quote":
          return result(
            api.POST("/v3/new-products/quotes", {
              body: {
                sku_id: sku,
                supplier_id: supplier,
                quantity: number("quantity"),
                unit_price: text("price"),
                currency: "RUB",
                exchange_rate: "1",
                shipping: text("shipping"),
                duties: text("duties"),
                tax: text("tax"),
                certification: text("certification"),
                source: text("source"),
                rate_date: due,
              },
            }),
          );
        case "launch":
          return result(
            api.POST("/v3/new-products/launches", {
              body: {
                idea_id: identity,
                idea_version: detail?.item.version ?? 1,
                idempotency_key: requestKey,
                source_note: text("source"),
                price_source_ref: text("priceSource"),
                cost_source_ref: text("costSource"),
                product: {
                  code: text("code"),
                  name: str(d.title),
                  category: text("category"),
                  price: text("price"),
                  cost: text("cost"),
                  stock: 0,
                  channels: [],
                  brand: "",
                },
              },
            }),
          );
      }
    },
    onSuccess: async (created) => {
      const idea = mode === "idea" && created && "data" in created ? (created.data as Row) : null;
      if (idea && researchNow && availability.available) {
        // IR23: the research starts right away; a failure keeps the saved idea and says why.
        try {
          await result(
            api.POST("/v3/new-products/ideas/{identity}/market-research", {
              params: { path: { identity: str(idea.id) } },
              body: { request_key: crypto.randomUUID() },
            }),
          );
        } catch (error) {
          toast.error(`${ir23.startFailed}: ${error instanceof Error ? error.message : t.failed}`);
        }
      }
      await Promise.all([
        client.invalidateQueries({ queryKey: key }),
        client.invalidateQueries({ queryKey: ["platform", "myday"] }),
      ]);
      toast.success(t.submitted);
      close();
      if (idea && onCreated) onCreated(ideaItem(str(idea.id), str(idea.title)));
    },
  });
  const title = {
    idea: u22.ideas.create,
    dossier: t.dossier,
    edit: t.edit,
    sample: t.newSample,
    rfq: t.newRFQ,
    quote: t.newQuote,
    launch: t.newLaunch,
    economy: t.economy,
    basis: t.basis,
    schedule: t.schedule,
    batch: t.batch,
  }[mode];
  const field = (
    name: string,
    label: string,
    initial?: unknown,
    type = "text",
    placeholder?: string,
    hint?: string,
  ) => (
    <Input
      key={name}
      name={name}
      label={label}
      type={type}
      required
      placeholder={placeholder}
      hint={hint}
      defaultValue={str(initial, "")}
      min={type === "number" ? "0" : undefined}
      step={type === "number" ? "0.01" : undefined}
    />
  );
  const linked = ["dossier", "edit", "sample", "quote", "rfq"].includes(mode);
  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    mutation.mutate(new FormData(e.currentTarget));
  };
  return (
    <Dialog
      open
      onOpenChange={(v) => {
        if (!v && !mutation.isPending) close();
      }}
      title={title}
      description={mode === "rfq" ? t.transport : mode === "idea" ? u22.ideas.createHint : mode === "dossier" ? u22.ideas.dossierHint : t.createHint}
    >
      <form className="stack np-form" onSubmit={submit}>
        <QueryState
          pending={options.isPending}
          error={options.error}
          retry={() => void options.refetch()}
        />
        {mode === "idea" && (
          <div className="u22-idea-explainer">
            <p>
              <strong>{u22.ideas.whatTitle}.</strong> {u22.ideas.what}
            </p>
            <p className="muted">{u22.ideas.next}</p>
            <p className="muted">{u22.ideas.example}</p>
          </div>
        )}
        {["dossier", "edit"].includes(mode) &&
          field("title", t.name, d.title)}
        {mode === "idea" && (
          <>
            {field("title", t.name, undefined, "text", u22.ideas.titlePlaceholder)}
            {field("concept", u22.ideas.concept, undefined, "text", u22.ideas.conceptPlaceholder)}
            <Input name="category" label={ir23.category} maxLength={100} placeholder={ir23.categoryPlaceholder} />
            <Input name="audience" label={ir23.audience} maxLength={300} placeholder={ir23.audiencePlaceholder} />
            {field("fees", t.fees, 30, "number", u22.ideas.feesPlaceholder)}
            {field("margin", t.margin, 20, "number", u22.ideas.marginPlaceholder)}
          </>
        )}
        {["dossier", "edit"].includes(mode) && (
          <>
            {field("owner", t.owner, d.owner)}
            {field("specification", t.specification, d.specification)}
          </>
        )}
        {mode === "basis" && (
          <>
            <Select
              label={t.basis}
              value={basisKind}
              onChange={setBasisKind}
              options={[
                { value: "packaging", label: t.packaging },
                { value: "contract", label: t.contract },
              ]}
            />
            {field("documentRef", t.documentRef)}
            {field("documentVersion", t.documentVersion)}
            {field("decidedBy", t.decidedBy)}
            <Checkbox
              label={t.confirmed}
              showLabel
              checked={confirmed}
              onChange={setConfirmed}
            />
          </>
        )}
        {["basis", "schedule", "batch"].includes(mode) &&
          field("source", t.source)}
        {["basis", "schedule"].includes(mode) && (
          <PeriodPicker
            mode="date"
            value={due}
            onChange={setDue}
            label={mode === "basis" ? t.observed : t.schedule}
            required
          />
        )}
        {linked && (
          <>
            <Select
              label={t.sku}
              value={sku || "none"}
              onChange={(v) => setSku(v === "none" ? "" : v)}
              options={[
                { value: "none", label: t.select },
                ...products.map((p) => ({
                  value: str(p.id),
                  label: str(p.code) + " · " + str(p.name),
                })),
              ]}
            />
            <Select
              label={t.supplier}
              value={supplier || "none"}
              onChange={(v) => setSupplier(v === "none" ? "" : v)}
              options={[
                { value: "none", label: t.select },
                ...suppliers.map((p) => ({
                  value: str(p.id),
                  label: str(p.name),
                })),
              ]}
            />
            {(!products.length || !suppliers.length) && (
              <small className="muted">{t.noOptions}</small>
            )}
          </>
        )}
        {["dossier", "edit"].includes(mode) && (
          <Select
            label={t.order}
            value={order || "none"}
            onChange={(v) => setOrder(v === "none" ? "" : v)}
            options={[
              { value: "none", label: t.select },
              ...rows(options.data?.data.orders)
                .filter((o) => o.sku_id === sku && o.supplier_id === supplier)
                .map((o) => ({
                  value: str(o.id),
                  label: `${str(o.quantity)} · ${status(o.status)}`,
                })),
            ]}
          />
        )}
        {["dossier", "edit", "sample", "rfq", "quote"].includes(mode) && (
          <PeriodPicker
            mode="date"
            label={
              mode === "rfq"
                ? t.deadline
                : mode === "quote"
                  ? t.rateDate
                  : t.due
            }
            value={due}
            onChange={setDue}
            required={["sample", "rfq", "quote"].includes(mode)}
          />
        )}
        {["sample", "quote", "rfq"].includes(mode) &&
          field("quantity", t.quantity, 1, "number")}
        {mode === "sample" && (
          <>
            <label className="field">
              <span>{t.criteria}</span>
              <textarea name="criteria" required aria-label={t.criteria} />
            </label>
            {field("note", t.note)}
          </>
        )}
        {mode === "rfq" && (
          <>
            {field("conditions", t.conditions)}
            {field("source", t.termsSource)}
          </>
        )}
        {["idea", "launch", "economy"].includes(mode) && (
          <>
            {field("price", t.price, d.price, "number", mode === "idea" ? u22.ideas.pricePlaceholder : undefined, mode === "idea" ? ir23.roughPrice : undefined)}
            {field("cost", t.cost, d.cost, "number", mode === "idea" ? u22.ideas.costPlaceholder : undefined, mode === "idea" ? ir23.roughCost : undefined)}
          </>
        )}
        {mode === "idea" && (
          <div className="stack ir23-research-now">
            <Checkbox label={ir23.researchNow} checked={researchNow && availability.available} disabled={!availability.available} onChange={setResearchNow} showLabel />
            <AIAvailabilityNotice availability={availability} />
            <small className="muted">{ir23.researchNowHint}</small>
          </div>
        )}
        {mode === "quote" && (
          <>
            {field("price", t.price, undefined, "number")}
            {field("source", t.quoteSource)}
            {[
              ["shipping", t.shipping],
              ["duties", t.duties],
              ["tax", t.tax],
              ["certification", t.certification],
            ].map(([n, l]) => field(n, l, undefined, "number"))}
          </>
        )}
        {mode === "launch" && (
          <>
            {field("code", t.code)}
            {field("category", t.category)}
            {field("source", t.source)}
            {field("priceSource", t.priceSource)}
            {field("costSource", t.costSource)}
          </>
        )}
        {mode === "economy" && (
          <>
            <Select
              label={t.channel}
              value={channel}
              onChange={setChannel}
              options={["WB", "Ozon", "B2B"].map((value) => ({
                value,
                label: value,
              }))}
            />
            {[
              ["fees", t.fees],
              ["logistics", t.logistics],
              ["ads", t.ads],
              ["returns", t.returns],
              ["tax", t.tax],
              ["margin", t.margin],
            ].map(([n, l]) => field(n, l, undefined, "number"))}
            {field("source", t.source)}
          </>
        )}
        <QueryState
          pending={false}
          error={mutation.error}
          retry={() => mutation.reset()}
        />
        <Button
          type="submit"
          variant="primary"
          disabled={
            mutation.isPending ||
            (["sample", "rfq", "quote"].includes(mode) &&
              (!sku || !supplier || !due))
          }
        >
          {t.save}
        </Button>
      </form>
    </Dialog>
  );
}
export function RecordAction({
  row,
  kind,
  action,
  done,
}: {
  row: Row;
  kind: "sample" | "rfq" | "launch";
  action: string;
  done: () => void;
}) {
  const [reason, setReason] = useState("");
  const [tracking, setTracking] = useState("");
  const [scores, setScores] = useState<Record<string, string>>({});
  const [requestKey] = useState(() => crypto.randomUUID());
  const client = useQueryClient();
  const mutation = useMutation({
    mutationFn: async () => {
      const identity = str(row.id),
        version = num(row.version);
      if (kind === "launch")
        return result(
          api.POST("/v3/new-products/launches/{identity}/actions", {
            params: { path: { identity } },
            body: {
              version,
              action: action as "approve" | "reject" | "create_draft",
              reason,
              idempotency_key: requestKey,
            },
          }),
        );
      if (kind === "rfq")
        return result(
          api.POST("/v3/new-products/rfqs/{identity}/events", {
            params: { path: { identity } },
            body: {
              version,
              kind: action as "outgoing" | "incoming" | "close" | "cancel",
              occurred_at: new Date().toISOString(),
              source: tracking,
              note: reason,
              idempotency_key: requestKey,
            },
          }),
        );
      if (action === "shipped" || action === "received")
        return result(
          api.PATCH("/v3/new-products/samples/{identity}/progress", {
            params: { path: { identity } },
            body: { version, action, tracking },
          }),
        );
      if (action === "evaluate")
        return result(
          api.POST("/v3/new-products/samples/{identity}/evaluation", {
            params: { path: { identity } },
            body: {
              version,
              reason,
              scores: (row.criteria as string[]).map((criterion) => ({
                criterion,
                score: Number(scores[criterion]),
                comment: reason,
              })),
            },
          }),
        );
      return result(
        api.POST("/v3/new-products/samples/{identity}/decision", {
          params: { path: { identity } },
          body: { version, action: action as "accepted" | "rejected", reason },
        }),
      );
    },
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: key });
      done();
    },
  });
  const title = t.actions[action] ?? t.evaluate;
  return (
    <Dialog
      open
      onOpenChange={(v) => {
        if (!v && !mutation.isPending) done();
      }}
      title={title}
      description={kind === "rfq" ? t.transport : t.actionHint}
    >
      <form
        className="stack np-form"
        onSubmit={(e) => {
          e.preventDefault();
          mutation.mutate();
        }}
      >
        <Input
          required
          label={t.reason}
          value={reason}
          onChange={(e) => setReason(e.target.value)}
          minLength={3}
        />
        {(action === "shipped" || kind === "rfq") && (
          <Input
            required
            label={kind === "rfq" ? t.source : t.tracking}
            value={tracking}
            onChange={(e) => setTracking(e.target.value)}
            minLength={3}
          />
        )}
        {action === "evaluate" &&
          (row.criteria as string[]).map((c) => (
            <Input
              key={c}
              label={`${c} · ${t.rating}`}
              type="number"
              min={1}
              max={5}
              step={1}
              required
              value={scores[c] ?? ""}
              onChange={(e) => setScores({ ...scores, [c]: e.target.value })}
            />
          ))}
        <QueryState
          pending={false}
          error={mutation.error}
          retry={() => mutation.reset()}
        />
        <Button type="submit" variant="primary" disabled={mutation.isPending}>
          {t.save}
        </Button>
      </form>
    </Dialog>
  );
}
