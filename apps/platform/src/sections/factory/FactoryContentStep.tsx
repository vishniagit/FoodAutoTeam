import { AIAvailabilityNotice, useAIAvailability } from "../../ui/AIAvailability";
import { AiProgress, aiPhase } from "../../ui/AiProgress";
import { u22 } from "../../i18n/u22";
import { Sparkles } from "lucide-react";
import { QueryState } from "../../shell/Screens";
import { Badge, Button, Input, Select } from "../../ui/primitives";
import { f } from "./copy";
import { statusName } from "./model";
import { useFactoryWizard } from "./useFactoryWizard";

export function FactoryContentStep({
  product,
  dirty,
  provider,
  step,
  categorySearch,
  setCategorySearch,
  job,
  setJob,
  form,
  canWrite,
  patch,
  categories,
  category,
  aiStarted,
  ai,
  status,
  latest,
  pending,
  hint,
  chooseCategory,
  apply,
}: Pick<ReturnType<typeof useFactoryWizard>,
  "product" | "dirty" | "provider" | "step" | "categorySearch" | "setCategorySearch" | "job" | "setJob" | "form" | "canWrite" | "patch" | "categories" | "category" | "aiStarted" | "ai" | "status" | "latest" | "pending" | "hint" | "chooseCategory" | "apply"
>) {
  const categoryAI = useAIAvailability("card_category", f.aiCategory, canWrite && step === 1);
  const contentAI = useAIAvailability("card_content", f.ai, canWrite && step === 1);
  return (
    step === 1 && (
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
            disabled={!canWrite || !!pending || !categoryAI.available}
            onClick={() => ai.mutate(true)}
          >
            {f.aiCategory}
          </Button>
          <Button
            icon={<Sparkles size={16} />}
            busy={!!pending && job?.job.task_code !== "card_category"}
            disabled={
              !canWrite || !!pending || !category.data?.complete || !contentAI.available
            }
            onClick={() => ai.mutate(false)}
          >
            {f.ai}
          </Button>
        </div>
        <AIAvailabilityNotice availability={categoryAI} />
        {categoryAI.message !== contentAI.message && <AIAvailabilityNotice availability={contentAI} />}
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
              onRetry={canWrite && (latest.task_code === "card_category" ? categoryAI.available : contentAI.available)
                ? () => ai.mutate(latest.task_code === "card_category") : undefined}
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
    )
  );
}
