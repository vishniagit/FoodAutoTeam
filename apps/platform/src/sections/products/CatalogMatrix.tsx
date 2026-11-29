import { DrillLink } from "../../experience/Navigation";
import { c } from "./catalog-copy";
import { matrixFormatCopy } from "../settings/matrix-format-copy";
import { FieldHelp } from "../../help/FieldHelp";
import { fieldHelp } from "../../help/field-copy";
import { useRef, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { toast } from "sonner";
import { api } from "../../api/client";
import type { Me } from "../../shell/model";
import { Dialog } from "../../ui/overlays";
import { Button, Checkbox, Input, Select } from "../../ui/primitives";
import { readFile } from "./catalog-model";
import { useCatalogMutation } from "./catalog-shared";
import {
  CopySkuId,
  MatrixDialog,
  ReviewIssue,
  type MatrixTarget,
} from "./MatrixDialogs";
import { matrix as t } from "./matrix-copy";
import {
  downloadMatrix,
  initialSelection,
  matrixGroups,
  matrixResult,
  type MatrixIssue,
  type MatrixPreview,
  type MatrixResult,
  type MatrixSKU,
} from "./matrix-model";
import { p } from "./copy";
import "./matrix.css";

const filterOptions = (map: Record<string, string>) => [
  { value: "all", label: "Все" },
  ...Object.entries(map).map(([value, label]) => ({ value, label })),
];
const defaults = {
  only_issues: true,
  provider: "all",
  kind: "all",
  status: "all",
  q: "",
  offset: 0,
} as const;
type Filters = {
  only_issues: boolean;
  provider: keyof typeof t.providers | "all";
  kind: MatrixSKU["kind"] | "all";
  status: "all" | "active" | "draft" | "paused" | "archived";
  q: string;
  offset: number;
};
const statuses = {
  active: p.statuses.active,
  draft: p.statuses.draft,
  paused: p.statuses.paused,
  archived: p.statuses.archived,
};
const headings = [
  t.id,
  t.code,
  t.name,
  t.kind,
  t.status,
  t.barcodeShort,
  ...Object.values(t.providers),
  t.composition,
  t.issues,
];

export function CatalogMatrix({ me }: { me: Me }) {
  const write = me.permissions.includes("catalog.write");
  const audit = me.permissions.includes("audit.read");
  const [filters, setFilters] = useState<Filters>(defaults);
  const [target, setTarget] = useState<MatrixTarget | null>(null);
  const [preview, setPreview] = useState<MatrixPreview | null>(null);
  const [outcome, setOutcome] = useState<MatrixResult | null>(null);
  const file = useRef<HTMLInputElement>(null);
  const query = useQuery({
    queryKey: ["platform", "products", "matrix", filters],
    queryFn: () =>
      matrixResult(
        api.GET("/v3/products/matrix", { params: { query: filters } }),
      ),
  });
  const upload = useMutation({
    mutationFn: async (doc: File) => {
      if (!doc.size) throw new Error(t.emptyWorkbook);
      return matrixResult(
        api.POST("/v3/products/matrix/preview", {
          body: { xlsx_base64: await readFile(doc) },
        }),
      );
    },
    onSuccess: (result) => {
      setOutcome(null);
      setPreview(result);
    },
  });
  const download = useMutation({
    mutationFn: downloadMatrix,
    onError: (error: Error) => toast.error(error.message),
  });
  const update = (next: Partial<Filters>) =>
    setFilters((current) => ({ ...current, offset: 0, ...next }));

  return (
    <section aria-label={t.title} className="stack mx-matrix">
      <div className="inline mx-actions">
        <input
          type="file"
          accept=".xlsx"
          hidden
          ref={file}
          aria-label={t.input}
          aria-describedby="matrix-upload-purpose"
          onChange={(event) => {
            const doc = event.target.files?.[0];
            if (doc) upload.mutate(doc);
            event.target.value = "";
          }}
        />
        {write && (
          <Button
            variant="primary"
            onClick={() => setTarget({ mode: "create" })}
          >
            {t.create}
          </Button>
        )}
        <Button
          disabled={upload.isPending}
          aria-describedby="matrix-upload-purpose"
          onClick={() => file.current?.click()}
        >
          {t.upload}
        </Button>
        <Button disabled={download.isPending} onClick={() => download.mutate()}>
          {t.download}
        </Button>
      </div>
      <p id="matrix-upload-purpose" className="muted">
        {t.uploadHint} <DrillLink href="/products?tab=import" title={c.imports} />.
      </p>
      {upload.error && <p role="alert">{upload.error.message}</p>}
      {outcome && (
        <div role="status" className="inline">
          <strong>
            {t.done} · {t.applied(outcome.items.length)}
          </strong>
          {audit && <a href={outcome.journal_url}>{t.historyLink}</a>}
        </div>
      )}
      <div className="mx-filters">
        <Input
          label={t.search}
          type="search"
          maxLength={120}
          value={filters.q}
          onChange={(event) => update({ q: event.target.value })}
        />
        <Select
          label={t.provider}
          value={filters.provider}
          options={filterOptions(t.providers)}
          onChange={(provider) =>
            update({ provider: provider as Filters["provider"] })
          }
        />
        <Select
          label={t.kind}
          value={filters.kind}
          options={filterOptions(t.kinds)}
          onChange={(kind) => update({ kind: kind as Filters["kind"] })}
        />
        <Select
          label={t.status}
          value={filters.status}
          options={filterOptions(statuses)}
          onChange={(status) => update({ status: status as Filters["status"] })}
        />
      </div>
      <div className="inline mx-actions">
        <label className="inline">
          <Checkbox
            checked={filters.only_issues}
            label={t.onlyIssues}
            onChange={(only_issues) => update({ only_issues })}
          />
          {t.onlyIssues}
        </label>
        <Button
          size="compact"
          variant="ghost"
          onClick={() => setFilters(defaults)}
        >
          {t.reset}
        </Button>
      </div>
      {query.error && <p role="alert">{query.error.message}</p>}
      {query.isPending && <p role="status">{p.loading}</p>}
      {query.data &&
        (query.data.items.length ? (
          <>
            <div
              className="mx-table-scroll"
              role="region"
              aria-label={t.title}
              tabIndex={0}
            >
              <table className="mx-table" role="table">
                <thead role="rowgroup">
                  <tr role="row">
                    {headings.map((label) => (
                      <th scope="col" key={label} role="columnheader">
                        {label}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody role="rowgroup">
                  {query.data.items.map((sku) => (
                    <MatrixRow
                      key={sku.id}
                      sku={sku}
                      write={write}
                      edit={setTarget}
                    />
                  ))}
                </tbody>
              </table>
            </div>
            <div className="inline mx-actions">
              {filters.offset > 0 && (
                <Button onClick={() => update({ offset: filters.offset - 50 })}>
                  {t.previousPage}
                </Button>
              )}
              <span>
                {t.rows(
                  filters.offset + 1,
                  filters.offset + query.data.items.length,
                  query.data.total,
                )}
              </span>
              {query.data.has_more && (
                <Button onClick={() => update({ offset: filters.offset + 50 })}>
                  {t.nextPage}
                </Button>
              )}
            </div>
          </>
        ) : (
          <div className="stack">
            <p>{t.empty}</p>
            {filters.offset > 0 && (
              <Button
                onClick={() =>
                  update({ offset: Math.max(0, filters.offset - 50) })
                }
              >
                {t.previousPage}
              </Button>
            )}
          </div>
        ))}
      {target && (
        <MatrixDialog
          target={target}
          close={() => setTarget(null)}
          write={write}
        />
      )}
      {preview && (
        <ImportPreview
          key={preview.sha256}
          preview={preview}
          write={write}
          close={() => setPreview(null)}
          done={(result) => {
            setOutcome(result);
            setPreview(null);
          }}
          onUpdate={setPreview}
        />
      )}
    </section>
  );
}

function MatrixRow({
  sku,
  write,
  edit,
}: {
  sku: MatrixSKU;
  write: boolean;
  edit: (target: MatrixTarget) => void;
}) {
  return (
    <tr role="row">
      <td role="cell" data-label={t.id}>
        <CopySkuId id={sku.id} />
      </td>
      <td role="cell" data-label={t.code}>
        <code
          title={
            sku.aliases.length
              ? `${t.previousCodes} · ${sku.aliases.join(", ")}`
              : undefined
          }
        >
          {sku.code}
        </code>
        {sku.aliases.length > 0 && (
          <small className="muted mx-aliases">{sku.aliases.join(", ")}</small>
        )}
      </td>
      <td role="cell" data-label={t.name}>
        <a href={`/products/${encodeURIComponent(sku.id)}?tab=data`}>
          {sku.name}
        </a>
        <div className="mx-row-actions">
          {write && (
            <>
              <Button
                size="compact"
                variant="ghost"
                onClick={() => edit({ mode: "code", sku })}
              >
                {t.editCode}
              </Button>
              <Button
                size="compact"
                variant="ghost"
                onClick={() => edit({ mode: "data", sku })}
              >
                {t.editData}
              </Button>
              <Button
                size="compact"
                variant="ghost"
                onClick={() => edit({ mode: "cards", sku })}
              >
                {t.editCards}
              </Button>
              {sku.kind !== "component" && (
                <Button
                  size="compact"
                  variant="ghost"
                  onClick={() => edit({ mode: "bundle", sku })}
                >
                  {t.editBundle}
                </Button>
              )}
            </>
          )}
          <Button
            size="compact"
            variant="ghost"
            onClick={() => edit({ mode: "history", sku })}
          >
            {t.history}
          </Button>
        </div>
      </td>
      <td role="cell" data-label={t.kind}>
        {t.kinds[sku.kind]}
      </td>
      <td role="cell" data-label={t.status}>
        {statuses[sku.status as keyof typeof statuses] ?? sku.status}
        {sku.status_reason && (
          <small className="mx-status-detail">{sku.status_reason}</small>
        )}
        {sku.status_note && (
          <small className="mx-status-detail">{sku.status_note}</small>
        )}
      </td>
      <td role="cell" data-label={t.barcode}>
        {sku.ean ?? "—"}
      </td>
      {Object.entries(t.providers).map(([provider, label]) => {
        const cards = sku.cards.filter((card) => card.provider === provider);
        return (
          <td role="cell" key={provider} data-label={label}>
            {cards.length ? (
              <ul className="mx-list">
                {cards.map((card) => (
                  <li key={card.id} title={card.name}>
                    {provider === "ym"
                      ? card.article || card.external_sku
                      : [card.article, card.external_sku]
                          .filter(Boolean)
                          .join(" · ")}
                  </li>
                ))}
              </ul>
            ) : (
              "—"
            )}
          </td>
        );
      })}
      <td role="cell" data-label={t.composition}>
        {sku.components.length ? (
          <ul className="mx-list">
            {sku.components.map((component) => (
              <li key={component.id} title={component.name}>
                {component.code} × {component.quantity}
              </li>
            ))}
          </ul>
        ) : (
          "—"
        )}
        {sku.ff_managed && <a href="/supply?tab=fulfillment">{t.ff}</a>}
      </td>
      <td role="cell" data-label={t.issues}>
        {sku.issues.length ? (
          <ul className="mx-list">
            {sku.issues.map((issue) => (
              <li key={issue}>{issue}</li>
            ))}
          </ul>
        ) : (
          "—"
        )}
      </td>
    </tr>
  );
}

function StatusChangeDetails({
  change,
}: {
  change: NonNullable<MatrixIssue["status_change"]>;
}) {
  return (
    <div className="mx-status-detail">
      <div>
        {t.currentStatus} ·{" "}
        {[change.current_label, change.current_reason, change.current_note]
          .filter(Boolean)
          .join(" · ")}
      </div>
      <div>
        {t.matrixStatus} · {change.matrix_status}
        {change.target_status === "archived" && ` · ${t.archiveReason}`}
      </div>
      {change.recent_sales && <div>{t.recentSales}</div>}
      {change.working_bundles.length > 0 && (
        <div>
          {t.workingBundles} · {change.working_bundles.join(", ")}
          {change.target_status !== "active" && ` · ${t.bundleImpact}`}
        </div>
      )}
    </div>
  );
}

function ImportPreview({
  preview,
  write,
  close,
  done,
  onUpdate,
}: {
  preview: MatrixPreview;
  write: boolean;
  close: () => void;
  done: (result: MatrixResult) => void;
  onUpdate: (preview: MatrixPreview) => void;
}) {
  const [selected, setSelected] = useState(() =>
    write ? initialSelection(preview.items) : [],
  );
  const [review, setReview] = useState<MatrixIssue | null>(null);
  const lastRequest = useRef<{ key: string; items: string } | null>(null);
  const apply = useCatalogMutation(async () => {
    const items = [...selected].sort().join(",");
    if (lastRequest.current?.items !== items)
      lastRequest.current = { key: crypto.randomUUID(), items };
    const result = await matrixResult(
      api.POST("/v3/products/matrix/apply", {
        body: {
          sha256: preview.sha256,
          selections: selected,
          idempotency_key: lastRequest.current.key,
        },
      }),
    );
    done(result);
  });
  if (review)
    return (
      <ReviewIssue
        issue={review}
        sha256={preview.sha256}
        close={() => setReview(null)}
        done={(result) => {
          setSelected((current) =>
            current.filter((id) =>
              result.items.some((item) => item.id === id && item.can_apply),
            ),
          );
          onUpdate(result);
        }}
      />
    );
  return (
    <Dialog
      title={t.preview}
      description={write ? t.previewHint : t.readPreviewHint}
      open
      onOpenChange={(open) => {
        if (!open && !apply.isPending) close();
      }}
    >
      <div className="stack">
        {!!preview.header_matches?.length && <details open>
          <summary>{matrixFormatCopy.headerMatches}</summary>
          <ul>{preview.header_matches.map(match => <li key={`${match.sheet}/${match.field}`}>
            {matrixFormatCopy.sheets[match.sheet]} · {match.header} → {match.canonical}
          </li>)}</ul>
        </details>}
        {!preview.items.length && <p>{t.noIssues}</p>}
        {matrixGroups.map((kind) => {
          const items = preview.items.filter((item) => item.kind === kind);
          if (!items.length) return null;
          return (
            <details
              className="mx-group"
              key={kind}
              open={
                items.some((item) => item.can_apply) ||
                kind === "needs_decision" ||
                kind === "matrix_error"
              }
            >
              <summary>
                {t.groups[kind]} ({items.length})
              </summary>
              {kind === "status_differs" && <FieldHelp title={t.groups.status_differs} text={fieldHelp.matrixStatus} />}
              <ul className="mx-list stack">
                {items.map((item) => (
                  <li key={item.id}>
                    <label className="mx-check">
                      {write && item.can_apply && (
                        <Checkbox
                          checked={selected.includes(item.id)}
                          label={`${item.code ?? ""} · ${item.message}`}
                          onChange={(checked) => {
                            if (!apply.isPending)
                              setSelected((ids) =>
                                checked
                                  ? [...ids, item.id]
                                  : ids.filter((id) => id !== item.id),
                              );
                          }}
                        />
                      )}
                      <span>
                        {[item.row && t.row(item.row), item.code, item.message]
                          .filter(Boolean)
                          .join(" · ")}
                      </span>
                    </label>
                    {item.status_change && (
                      <StatusChangeDetails change={item.status_change} />
                    )}
                    {item.href && <a href={item.href}>{t.ff}</a>}
                    {write && item.decision_actions.length > 0 && (
                      <Button
                        size="compact"
                        disabled={apply.isPending}
                        onClick={() => setReview(item)}
                      >
                        {t.review}
                      </Button>
                    )}
                  </li>
                ))}
              </ul>
            </details>
          );
        })}
        {apply.error && <p role="alert">{apply.error.message}</p>}
        {write && (
          <div className="inline">
            <Button
              variant="primary"
              disabled={
                !selected.length || selected.length > 250 || apply.isPending
              }
              onClick={() => apply.mutate()}
            >
              {apply.isPending ? t.applying : t.apply}
            </Button>
            <span>
              {t.selected(selected.length)}
              {selected.length > 250 ? ` · ${t.maxSelections}` : ""}
            </span>
          </div>
        )}
      </div>
    </Dialog>
  );
}
