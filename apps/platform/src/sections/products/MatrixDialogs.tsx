import { FieldHelp } from "../../help/FieldHelp";
import { fieldHelp } from "../../help/field-copy";
import { useState, type FormEvent, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { toast } from "sonner";
import { api } from "../../api/client";
import { Dialog } from "../../ui/overlays";
import { Button, Input, Select } from "../../ui/primitives";
import { useCatalogMutation, ChoicePicker } from "./catalog-shared";
import { matrix as t } from "./matrix-copy";
import {
  matrixResult,
  type MatrixCard,
  type MatrixIssue,
  type MatrixPreview,
  type MatrixSKU,
  type Provider,
} from "./matrix-model";

export type MatrixTarget =
  | { mode: "create" }
  | { mode: "code" | "data" | "cards" | "bundle" | "history"; sku: MatrixSKU };
const options = (items: Record<string, string>) =>
  Object.entries(items).map(([value, label]) => ({ value, label }));
const cardLabel = (
  card: Pick<MatrixCard, "external_sku" | "article" | "name">,
) => [card.external_sku, card.article, card.name].filter(Boolean).join(" · ");

export function CopySkuId({ id }: { id: string }) {
  return (
    <span className="inline mx-id">
      <code title={id}>{id.slice(0, 8)}</code>
      <Button
        type="button"
        size="compact"
        variant="ghost"
        aria-label={`${t.copy} ${t.id} ${id.slice(0, 8)}`}
        onClick={() =>
          void (async () => {
            try {
              await navigator.clipboard.writeText(id);
              toast.success(t.copied);
            } catch {
              toast.error(t.copyError);
            }
          })()
        }
      >
        {t.copy}
      </Button>
    </span>
  );
}

export function MatrixDialog({
  target,
  close,
  write,
}: {
  target: MatrixTarget;
  close: () => void;
  write: boolean;
}) {
  switch (target.mode) {
    case "create":
      return <Create close={close} />;
    case "code":
      return <EditCode sku={target.sku} close={close} />;
    case "data":
      return <EditData sku={target.sku} close={close} />;
    case "cards":
      return <Cards sku={target.sku} close={close} />;
    case "bundle":
      return <Bundle sku={target.sku} close={close} />;
    case "history":
      return <History sku={target.sku} close={close} write={write} />;
  }
}

function Editor({
  title,
  description,
  children,
  close,
  pending,
  error,
  submit,
}: {
  title: string;
  description: string;
  children: ReactNode;
  close: () => void;
  pending: boolean;
  error: Error | null;
  submit: (form: FormData) => void;
}) {
  const onSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    submit(new FormData(event.currentTarget));
  };
  return (
    <Dialog
      open
      onOpenChange={(open) => {
        if (!open && !pending) close();
      }}
      title={title}
      description={description}
    >
      <form className="stack" onSubmit={onSubmit}>
        {children}
        {error && <p role="alert">{error.message}</p>}
        <div className="inline">
          <Button type="submit" disabled={pending}>
            {t.save}
          </Button>
          <Button
            type="button"
            variant="ghost"
            disabled={pending}
            onClick={close}
          >
            {t.cancel}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

const text = (form: FormData, name: string) =>
  String(form.get(name) ?? "").trim();

function Create({ close }: { close: () => void }) {
  const [kind, setKind] = useState("product");
  const mutation = useCatalogMutation(
    (form: FormData) =>
      matrixResult(
        api.POST("/v3/products/matrix/items", {
          body: {
            code: text(form, "code"),
            name: text(form, "name"),
            ean: text(form, "ean") || null,
            is_component: kind === "component",
          },
        }),
      ),
    close,
  );
  return (
    <Editor
      title={t.create}
      description={t.createHint}
      close={close}
      pending={mutation.isPending}
      error={mutation.error}
      submit={mutation.mutate}
    >
      <Input name="code" label={t.code} labelAside={<FieldHelp title={t.code} text={fieldHelp.matrixCode} />} required minLength={2} maxLength={64} />
      <Input
        name="name"
        label={t.name} labelAside={<FieldHelp title={t.name} text={fieldHelp.matrixName} />}
        required
        minLength={3}
        maxLength={200}
      />
      <Input name="ean" label={t.barcode} labelAside={<FieldHelp title={t.barcode} text={fieldHelp.matrixBarcode} />} inputMode="numeric" maxLength={13} />
      <Select
        label={t.kind}
        value={kind}
        onChange={setKind}
        options={options({
          product: t.kinds.product,
          component: t.kinds.component,
        })}
      />
    </Editor>
  );
}

function EditCode({ sku, close }: { sku: MatrixSKU; close: () => void }) {
  const mutation = useCatalogMutation(
    (form: FormData) =>
      matrixResult(
        api.POST("/v3/products/catalog/items/{id}/code", {
          params: { path: { id: sku.id } },
          body: {
            version: sku.version,
            code: text(form, "code"),
            reason: text(form, "reason"),
          },
        }),
      ),
    close,
  );
  return (
    <Editor
      title={t.editCode}
      description={t.codeHint}
      close={close}
      pending={mutation.isPending}
      error={mutation.error}
      submit={mutation.mutate}
    >
      <CopySkuId id={sku.id} />
      <Input
        name="code"
        label={t.code} labelAside={<FieldHelp title={t.code} text={fieldHelp.matrixCode} />}
        defaultValue={sku.code}
        required
        minLength={2}
        maxLength={64}
      />
      <Input
        name="reason"
        label={t.reason}
        required
        minLength={3}
        maxLength={500}
      />
    </Editor>
  );
}

function EditData({ sku, close }: { sku: MatrixSKU; close: () => void }) {
  const mutation = useCatalogMutation(
    (form: FormData) =>
      matrixResult(
        api.PATCH("/v3/products/matrix/items/{id}/data", {
          params: { path: { id: sku.id } },
          body: {
            version: sku.version,
            name: text(form, "name"),
            ean: text(form, "ean") || null,
          },
        }),
      ),
    close,
  );
  return (
    <Editor
      title={t.editData}
      description={sku.code}
      close={close}
      pending={mutation.isPending}
      error={mutation.error}
      submit={mutation.mutate}
    >
      <CopySkuId id={sku.id} />
      <Input
        name="name"
        label={t.name}
        defaultValue={sku.name}
        required
        minLength={3}
        maxLength={200}
      />
      <Input
        name="ean"
        label={t.barcode}
        defaultValue={sku.ean ?? ""}
        inputMode="numeric"
        maxLength={13}
      />
    </Editor>
  );
}

function Cards({ sku, close }: { sku: MatrixSKU; close: () => void }) {
  const [provider, setProvider] = useState<Provider>("wb");
  const [q, setQ] = useState("");
  const [offset, setOffset] = useState(0);
  const [offerId, setOfferId] = useState("none");
  const [packaging, setPackaging] = useState<keyof typeof t.packings>(
    sku.kind === "bundle" ? "bundle" : "product",
  );
  const [factor, setFactor] = useState(1);
  const candidates = useQuery({
    queryKey: ["platform", "products", "matrix", "cards", provider, q, offset],
    queryFn: () =>
      matrixResult(
        api.GET("/v3/products/catalog/offers", {
          params: { query: { provider, q, offset } },
        }),
      ),
  });
  const available =
    candidates.data?.items.filter((offer) => offer.sku_id !== sku.id) ?? [];
  const attach = useCatalogMutation(
    (offer: (typeof available)[number]) =>
      matrixResult(
        api.PUT("/v3/products/catalog/offers/mapping", {
          body: {
            items: [
              {
                offer_id: offer.id,
                sku_id: sku.id,
                sku_version: sku.version,
                version: offer.version,
                packaging,
                unit_factor: packaging === "bundle" ? 1 : factor,
              },
            ],
          },
        }),
      ),
    close,
  );
  const detach = useCatalogMutation(
    (offer: MatrixCard) =>
      matrixResult(
        api.POST("/v3/products/catalog/offers/{identity}/unlink", {
          params: { path: { identity: offer.id } },
          body: { version: offer.version },
        }),
      ),
    close,
  );
  const busy = attach.isPending || detach.isPending;
  const offer = available.find((item) => item.id === offerId);
  const linked = sku.cards.filter((card) => card.provider === provider);
  return (
    <Dialog
      open
      onOpenChange={(open) => {
        if (!open && !busy) close();
      }}
      title={t.editCards}
      description={t.cardHint}
    >
      <div className="stack">
        <CopySkuId id={sku.id} />
        <Select
          label={t.provider}
          value={provider}
          options={options(t.providers)}
          onChange={(value) => {
            setProvider(value as Provider);
            setQ("");
            setOffset(0);
            setOfferId("none");
          }}
        />
        {linked.length ? (
          <ul className="stack mx-list">
            {linked.map((card) => (
              <li key={card.id} className="inline">
                <span>{cardLabel(card)}</span>
                <Button disabled={busy} onClick={() => detach.mutate(card)}>
                  {t.detach}
                </Button>
              </li>
            ))}
          </ul>
        ) : (
          <p>{t.noCards}</p>
        )}
        {sku.status !== "archived" && (
          <>
            <Input
              label={t.searchCards}
              value={q}
              maxLength={120}
              onChange={(event) => {
                setQ(event.target.value);
                setOffset(0);
                setOfferId("none");
              }}
            />
            <Select
              label={t.selectCard}
              value={offerId}
              onChange={setOfferId}
              options={[
                { value: "none", label: t.selectCard },
                ...available.map((card) => ({
                  value: card.id,
                  label: [cardLabel(card), card.sku_name]
                    .filter(Boolean)
                    .join(" · "),
                })),
              ]}
            />
            <div className="inline">
              {offset > 0 && (
                <Button
                  onClick={() => {
                    setOffset(offset - 25);
                    setOfferId("none");
                  }}
                >
                  {t.previousPage}
                </Button>
              )}
              {candidates.data?.has_more && (
                <Button
                  onClick={() => {
                    setOffset(offset + 25);
                    setOfferId("none");
                  }}
                >
                  {t.nextPage}
                </Button>
              )}
            </div>
            <Select
              label={t.packing} labelAside={<FieldHelp title={t.packing} text={fieldHelp.packaging} />}
              value={packaging}
              onChange={(value) =>
                setPackaging(value as keyof typeof t.packings)
              }
              options={options(t.packings)}
            />
            {packaging !== "bundle" && (
              <Input
                type="number"
                label={t.factor} labelAside={<FieldHelp title={t.factor} text={fieldHelp.multiple} />}
                min={1}
                max={10000}
                value={factor || ""}
                onChange={(event) => setFactor(Number(event.target.value))}
              />
            )}
            <Button
              disabled={
                busy ||
                !offer ||
                (packaging !== "bundle" &&
                  (!Number.isInteger(factor) || factor < 1 || factor > 10000))
              }
              onClick={() => {
                if (offer) attach.mutate(offer);
              }}
            >
              {t.attach}
            </Button>
          </>
        )}
        {(attach.error || detach.error || candidates.error) && (
          <p role="alert">
            {(attach.error || detach.error || candidates.error)?.message}
          </p>
        )}
      </div>
    </Dialog>
  );
}

function Bundle({ sku, close }: { sku: MatrixSKU; close: () => void }) {
  const [components, setComponents] = useState(() =>
    sku.components.map((component) => ({ ...component, key: component.id })),
  );
  const mutation = useCatalogMutation(
    () =>
      matrixResult(
        api.PUT("/v3/products/matrix/items/{id}/bundle", {
          params: { path: { id: sku.id } },
          body: {
            version: sku.version,
            components: components.map((component) => ({
              component_id: component.id,
              quantity: component.quantity,
            })),
          },
        }),
      ),
    close,
  );
  const valid =
    components.every(
      (component) =>
        component.id &&
        component.id !== sku.id &&
        component.quantity >= 1 &&
        component.quantity <= 10000,
    ) &&
    new Set(components.map((component) => component.id)).size ===
      components.length;
  if (sku.ff_managed)
    return (
      <Dialog
        title={t.editBundle}
        description={sku.code}
        open
        onOpenChange={(open) => {
          if (!open) close();
        }}
      >
        <a href="/supply?tab=fulfillment">{t.ff}</a>
      </Dialog>
    );
  return (
    <Dialog
      title={t.editBundle}
      description={t.bundleHint}
      open
      onOpenChange={(open) => {
        if (!open && !mutation.isPending) close();
      }}
    >
      <form
        className="stack"
        onSubmit={(event) => {
          event.preventDefault();
          if (valid) mutation.mutate();
        }}
      >
        <CopySkuId id={sku.id} />
        {components.map((component) => (
          <fieldset key={component.key} className="stack mx-component">
            <ChoicePicker
              value={component.id}
              initial={component.name ? component : undefined}
              onChange={(id) =>
                setComponents((items) =>
                  items.map((item) =>
                    item.key === component.key
                      ? { ...item, id, name: "" }
                      : item,
                  ),
                )
              }
            />
            <Input
              label={t.quantity} labelAside={<FieldHelp title={t.quantity} text={fieldHelp.component} />}
              type="number"
              min={1}
              max={10000}
              value={component.quantity || ""}
              required
              onChange={(event) =>
                setComponents((items) =>
                  items.map((item) =>
                    item.key === component.key
                      ? { ...item, quantity: Number(event.target.value) }
                      : item,
                  ),
                )
              }
            />
            <Button
              type="button"
              variant="ghost"
              onClick={() =>
                setComponents((items) =>
                  items.filter((item) => item.key !== component.key),
                )
              }
            >
              {t.removeComponent}
            </Button>
          </fieldset>
        ))}
        <div className="inline">
          <Button
            type="button"
            variant="ghost"
            disabled={components.length >= 100}
            onClick={() =>
              setComponents((items) => [
                ...items,
                {
                  key: crypto.randomUUID(),
                  id: "",
                  code: "",
                  name: "",
                  quantity: 1,
                },
              ])
            }
          >
            {t.addComponent}
          </Button>
          <Button type="submit" disabled={!valid || mutation.isPending}>
            {t.save}
          </Button>
        </div>
        {mutation.error && <p role="alert">{mutation.error.message}</p>}
      </form>
    </Dialog>
  );
}

function History({
  sku,
  close,
  write,
}: {
  sku: MatrixSKU;
  close: () => void;
  write: boolean;
}) {
  const [release, setRelease] = useState("");
  const query = useQuery({
    queryKey: ["platform", "products", "matrix", "history", sku.id],
    queryFn: () =>
      matrixResult(
        api.GET("/v3/products/catalog/items/{id}/codes", {
          params: { path: { id: sku.id } },
        }),
      ),
  });
  const mutation = useCatalogMutation(
    (form: FormData) =>
      matrixResult(
        api.POST("/v3/products/catalog/items/{id}/codes/release", {
          params: { path: { id: sku.id } },
          body: { code: release, reason: text(form, "reason") },
        }),
      ),
    () => setRelease(""),
  );
  if (release)
    return (
      <Editor
        title={t.release}
        description={`${release}. ${t.releaseHint}`}
        close={() => setRelease("")}
        pending={mutation.isPending}
        error={mutation.error}
        submit={mutation.mutate}
      >
        <Input
          label={t.reason}
          name="reason"
          required
          minLength={3}
          maxLength={500}
        />
      </Editor>
    );
  return (
    <Dialog
      title={t.history}
      description={t.historyHint}
      open
      onOpenChange={(open) => {
        if (!open) close();
      }}
    >
      <div className="stack">
        <CopySkuId id={sku.id} />
        {query.error && <p role="alert">{query.error.message}</p>}
        {query.data?.aliases.length ? (
          <ul className="stack mx-list">
            {query.data.aliases.map((alias) => (
              <li className="inline" key={alias.code}>
                <code>{alias.code}</code>
                {write && (
                  <Button onClick={() => setRelease(alias.code)}>
                    {t.releaseLabel(alias.code)}
                  </Button>
                )}
              </li>
            ))}
          </ul>
        ) : null}
        {query.data?.items.length ? (
          <ol className="stack mx-list">
            {query.data.items.map((item) => (
              <li key={item.id}>
                <strong>{t.events[item.action] ?? item.action}</strong> ·{" "}
                {item.summary}
                <div className="muted">
                  {new Date(item.at).toLocaleDateString("ru-RU")} · {item.actor}
                </div>
                {item.reason && <div>{item.reason}</div>}
              </li>
            ))}
          </ol>
        ) : (
          query.data && <p>{t.noHistory}</p>
        )}
      </div>
    </Dialog>
  );
}

export function ReviewIssue({
  issue,
  sha256,
  close,
  done,
}: {
  issue: MatrixIssue;
  sha256: string;
  close: () => void;
  done: (preview: MatrixPreview) => void;
}) {
  const [action, setAction] =
    useState<(typeof issue.decision_actions)[number]>("keep");
  const [skuId, setSkuId] = useState(issue.sku_id ?? "");
  const mutation = useCatalogMutation(
    async (form: FormData) => {
      const target =
        action === "link" && skuId
          ? await matrixResult(
              api.GET("/v3/products/catalog/items/{identity}/data", {
                params: { path: { identity: skuId } },
              }),
            )
          : undefined;
      const result = await matrixResult(
        api.POST("/v3/products/matrix/decision", {
          body: {
            sha256,
            issue_id: issue.id,
            action,
            reason: text(form, "reason"),
            sku_id: target?.core.id,
            sku_version: target?.core.version,
            packaging: "product",
            unit_factor: 1,
          },
        }),
      );
      done(result);
    },
    close,
    t.reviewSaved,
  );
  return (
    <Editor
      title={t.review}
      description={issue.offer_id ? t.reviewCard : t.reviewError}
      submit={mutation.mutate}
      close={close}
      pending={mutation.isPending}
      error={mutation.error}
    >
      <p>{issue.message}</p>
      <Select
        label={t.action}
        value={action}
        onChange={(value) => setAction(value as typeof action)}
        options={issue.decision_actions.map((value) => ({
          value,
          label: t.reviewActions[value],
        }))}
      />
      {action === "link" && (
        <ChoicePicker
          value={skuId}
          onChange={setSkuId}
          initial={
            issue.sku_id && issue.code
              ? { id: issue.sku_id, name: issue.code }
              : undefined
          }
        />
      )}
      <Input
        label={t.reason}
        name="reason"
        minLength={3}
        maxLength={500}
        required
      />
    </Editor>
  );
}
