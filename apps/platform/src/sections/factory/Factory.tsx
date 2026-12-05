import { DryRunBanner } from "../../ui/DataWarning";
import { effectiveRoles } from "../../shell/model";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { type Me } from "../../shell/model";
import { result } from "./request";
import { QueryState } from "../../shell/Screens";
import { EmptyState } from "../../ui/primitives";
import { Tabs } from "../../ui/ContentTabs";
import { Photo } from "../products/shared";
import Actions, { ActionDetail } from "./Actions";
import { useExperience } from "../../experience/context";
import { f } from "./copy";
import "./factory.css";
import { ProductDrop } from "../../ui/DragDrop";
import { PageHeader } from "../../ui/primitives";
import { SearchSelect } from "../../ui/SearchSelect";
import { readable } from "../../i18n/readable";
import { Wizard } from "./FactoryWizard";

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
      <DryRunBanner liveWrites={me.live_writes} />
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
