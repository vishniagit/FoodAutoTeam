import { AIAvailabilityNotice, useAIAvailability } from "../../ui/AIAvailability";
import { useState, type ReactNode } from "react";
import { AiProgress, aiPhase } from "../../ui/AiProgress";
import { u22 } from "../../i18n/u22";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ApiError, result } from "../../api/result";
import { quickInput } from "../../i18n/in1-copy";
import { ParameterConflict } from "../../ui/QuickInputActions";
import { api } from "../../api/client";
import type { components } from "../../api/schema";
import { type Me } from "../../shell/model";
import {
  Button,
  Card,
  Checkbox,
  Input,
  Select,
  Badge,
  FormSection,
} from "../../ui/primitives";
import { Failure, State, Table, text, record } from "../../ui/Operations";
import { money, date } from "../../lib/format";
import { downloadWorkbook } from "../../ui/WorkbookExport";
import { catalogResult as response, readFile } from "../products/catalog-model";
import { x14 as t } from "../../i18n/x14";
import {
  complete,
  remaining,
  headerKey,
  type Mapping,
  type Target,
} from "./model";
import "./imports.css";
import CatalogHistory from "./CatalogHistory";
import { bank } from "../../i18n/bank";

type Source = Pick<
  components["schemas"]["ImportNormalize"],
  "filename" | "content" | "sheet" | "header_row"
>;
const defaultTransform: components["schemas"]["ColumnTransform"] = {
  date_format: "auto",
  decimal: ",",
  multiplier: 1,
  sign: 1,
};
const reasons = (value: unknown): unknown[] =>
  Array.isArray(value) ? value : [];
type Inspection = components["schemas"]["ImportInspection"];
type Review = components["schemas"]["ImportReview"];
type Normalize = components["schemas"]["ImportNormalize"];
type Selection =
  components["schemas"]["apps__api__domains__sku_matrix__Selection"];

export function ImportLaunch({ target }: { target: Target }) {
  return (
    <Button asChild>
      <a href={`/settings?tab=import&target=${target}`}>{t.title}</a>
    </Button>
  );
}

export default function Wizard({
  me,
  initialTarget,
  fileNote,
}: {
  me: Me;
  initialTarget?: Target;
  fileNote?: ReactNode;
}) {
  const client = useQueryClient();
  const [step, setStep] = useState(0),
    [file, setFile] = useState<File>(),
    [source, setSource] = useState<Source>();
  const [inspection, setInspection] = useState<Inspection>();
  const [target, setTarget] = useState<Target>(initialTarget ?? "products");
  const bankTarget = target === "bank_statement";
  const availability = useAIAvailability("import_mapping", t.ai, !bankTarget && (!!initialTarget || !!me.id));
  const [columns, setColumns] = useState<Mapping[]>([]),
    [review, setReview] = useState<Review>();
  const [busy, setBusy] = useState(false),
    [error, setError] = useState<unknown>();
  const [jobId, setJobId] = useState<string>(),
    [asOf, setAsOf] = useState(new Date().toISOString().slice(0, 10));
  const [note, setNote] = useState(""),
    [name, setName] = useState(""),
    [confirmed, setConfirmed] = useState(false);
  const [requestKey, setRequestKey] = useState(() => crypto.randomUUID());
  const [resolutions, setResolutions] = useState<Normalize["resolutions"]>({});
  const [productSelections, setProductSelections] = useState<Selection[]>([]);
  const [templateName, setTemplateName] = useState(""),
    [templateSaved, setTemplateSaved] = useState(false);
  const [mappingStarted, setMappingStarted] = useState<number | null>(null);
  const [bankOutcome, setBankOutcome] = useState<components["schemas"]["BankStatementResult"]>();
  const catalog = useQuery({
    queryKey: ["platform", "imports", "catalog"],
    queryFn: () => response(api.GET("/v3/imports/catalog")),
  });
  const mayUseInitial = initialTarget && catalog.data?.targets.some(({ key }) => key === initialTarget);
  const fields =
    catalog.data?.targets.find((x) => x.key === target)?.fields ?? [];
  const job = useQuery({
    queryKey: ["platform", "imports", "mapping", jobId],
    enabled: !!jobId,
    queryFn: () =>
      response(
        api.GET("/v3/imports/mapping/{identity}", {
          params: { path: { identity: jobId! } },
        }),
      ),
    refetchInterval: (q) =>
      q.state.data &&
      ["done", "failed", "cancelled"].includes(q.state.data.status)
        ? false
        : 1000,
  });
  const dictionaries = useQuery({
    queryKey: ["platform", "imports", "dictionaries", target],
    enabled: !!review?.dictionary_values.length,
    queryFn: async () => {
      const kinds = [
        ...new Set(fields.flatMap((f) => (f.dictionary ? [f.dictionary] : []))),
      ];
      return Object.fromEntries(
        await Promise.all(
          kinds.map(
            async (kind) =>
              [
                kind,
                await response(
                  api.GET("/v3/dictionaries/{kind}", {
                    params: { path: { kind } },
                  }),
                ),
              ] as const,
          ),
        ),
      );
    },
  });
  async function run(action: () => Promise<void>) {
    setBusy(true);
    setError(undefined);
    try {
      await action();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }
  const body = (): Normalize => ({
    ...source!,
    target,
    columns,
    as_of: asOf,
    resolutions,
  });
  async function inspectFile(nextTarget?: Target) {
    const input = source ?? {
      filename: file!.name,
      content: await readFile(file!, 10 * 1024 * 1024),
    };
    const data = await response(
      api.POST("/v3/imports/inspect", {
        body: { ...input, target: nextTarget ?? (mayUseInitial ? initialTarget : undefined) },
      }),
    );
    setSource({ ...input, sheet: data.sheet, header_row: data.header_row });
    setInspection(data);
    setTarget(nextTarget ?? data.suggested_target ?? target);
    setColumns(data.mapping);
    setJobId(undefined);
  }
  async function preview() {
    const data = await response(
      api.POST("/v3/imports/preview", { body: body() }),
    );
    setReview(data);
    setConfirmed(false);
    setStep(3);
    setRequestKey(crypto.randomUUID());
    if (target === "products") {
      const rows = data.preview as components["schemas"]["ImportPreview"];
      setProductSelections(
        (rows.rows ?? []).map((r) => {
          const candidates = r.candidates.filter((c) =>
            c.reasons.some((s) =>
              ["exact_ean", "exact_internal_code"].includes(s),
            ),
          );
          const candidate = candidates.length === 1 ? candidates[0] : undefined;
          return {
            row: r.row,
            mode:
              r.defects.length || candidates.length > 1
                ? "skip"
                : candidate
                  ? candidate.changes?.length
                    ? "update"
                    : "existing"
                  : "create",
            sku_id: candidate?.sku_id,
            sku_version: candidate?.sku_version,
            reason: "Импорт данных: подтверждено в мастере",
          };
        }),
      );
    }
  }
  async function apply() {
    const data = review!;
    if (target === "products") {
      const p = data.preview as components["schemas"]["ImportPreview"];
      const outcome = await response(
        api.POST("/v3/products/catalog/import/apply", {
          body: {
            ...(data.destination as components["schemas"]["apps__api__domains__sku_matrix__Preview"]),
            source_sha256: p.source_sha256,
            catalog_hash: p.catalog_hash,
            selections: productSelections,
            idempotency_key: requestKey,
          },
        }),
      );
      if (outcome.failed) throw new Error(t.failed);
    } else if (target === "costs")
      await response(
        api.POST("/v3/finance/cost-import/apply", {
          body: {
            filename: data.filename,
            content: data.content,
            preview_hash: text(data.preview.preview_hash),
            request_key: requestKey,
            effective_on: asOf,
            note,
          },
        }),
      );
    else if (target === "cash")
      await response(
        api.POST("/v3/finance/imports/{identity}/apply", {
          params: { path: { identity: text(data.preview.id) } },
          body: { version: Number(data.preview.version) },
        }),
      );
    else if (target === "procurement")
      await result(api.POST("/v3/imports/procurement/apply", {
        body: { ...body(), target: "procurement", expected: (data.preview as components["schemas"]["ParameterPreview"]).expected },
      }));
    else if (bankTarget) {
      const outcome = await response(
        api.POST("/v3/finance/bank-statements/{identity}/apply", {
          params: { path: { identity: text(data.preview.id) } },
          body: { version: Number(data.preview.version) },
        }),
      );
      setBankOutcome(outcome);
      await Promise.all([
        client.invalidateQueries({ queryKey: ["platform", "finance"] }),
        client.invalidateQueries({ queryKey: ["platform", "myday"] }),
      ]);
    } else if (target === "warehouse")
      await response(
        api.POST("/v3/supply/warehouse/file", {
          body: {
            ...(data.destination as components["schemas"]["WarehouseFile"]),
            dry_run: false,
            preview_hash: text(data.preview.preview_hash),
          },
        }),
      );
    else
      await response(
        api.POST("/v3/tables/import/apply", {
          body: {
            ...(data.destination as Omit<
              components["schemas"]["ImportApply"],
              "name"
            >),
            name: name || source!.filename,
          },
        }),
      );
    void client.invalidateQueries({ queryKey: ["platform", "myday", "inputs"] });
    if (target === "costs" || target === "procurement")
      void client.invalidateQueries({ queryKey: ["platform", target === "costs" ? "finance" : "supply"] });
    setStep(4);
  }
  async function saveTemplate() {
    const byColumn = Object.fromEntries(
      inspection!.columns.map((c) => [c.column, headerKey(c.label)]),
    );
    await response(
      api.POST("/v3/imports/templates", {
        body: {
          target,
          name: templateName,
          header_signature: inspection!.signature,
          mapping: Object.fromEntries(
            columns
              .filter((c) => c.field)
              .map((c) => [byColumn[c.column], c.field!]),
          ),
          transforms: Object.fromEntries(
            columns
              .filter((c) => c.field)
              .map((c) => [
                byColumn[c.column],
                c.transform ?? defaultTransform,
              ]),
          ),
        },
      }),
    );
    setTemplateSaved(true);
  }
  return (
    <div className="stack dashboard-gap x14-imports">
      <nav className="x14-steps" aria-label={t.title}>
        {t.steps.map((label, i) => (
          <span key={label} aria-current={step === i ? "step" : undefined}>
            <Badge>{i + 1}</Badge> {label}
          </span>
        ))}
      </nav>
      <State query={catalog} />
      {target === "procurement" ? <ParameterConflict error={error} /> : <Failure error={error} />}
      {catalog.data?.targets.length === 0 && <p>{t.noAccess}</p>}
      {step === 0 && (
        <Card title={t.steps[0]}>
          <FormSection>
            <Input
              label={t.file}
              type="file"
              accept=".xlsx,.csv"
              hint={t.fileHint}
              onChange={(e) => {
                setFile(e.target.files?.[0]);
                setSource(undefined);
                setInspection(undefined);
                setReview(undefined);
                setResolutions({});
              }}
            />
            {fileNote}
            {target === "procurement" && mayUseInitial && <p>{quickInput.procurementFile}</p>}
            <Button
              variant="primary"
              disabled={!file || busy || !catalog.data?.targets.length}
              onClick={() =>
                void run(async () => {
                  await inspectFile();
                  setStep(1);
                })
              }
            >
              {t.inspect}
            </Button>
          </FormSection>
        </Card>
      )}
      {step === 1 && inspection && (
        <Card title={t.steps[1]}>
          <FormSection>
            <Select
              label={t.target}
              value={target}
              options={(catalog.data?.targets ?? []).map((x) => ({
                value: x.key,
                label: x.label,
              }))}
              onChange={(v) => setTarget(v as Target)}
            />
            <Select
              label={t.sheet}
              value={source?.sheet ?? ""}
              options={inspection.sheets.map((s) => ({ value: s, label: s }))}
              onChange={(sheet) =>
                setSource({ ...source!, sheet, header_row: undefined })
              }
            />
            <Input
              label={t.header}
              type="number"
              min={1}
              max={1000}
              value={source?.header_row ?? ""}
              onChange={(e) =>
                setSource({
                  ...source!,
                  header_row: Number(e.target.value) || undefined,
                })
              }
            />
            <div className="x14-actions">
              <Button onClick={() => setStep(0)}>{t.back}</Button>
              <Button
                variant="primary"
                disabled={busy}
                onClick={() =>
                  void run(async () => {
                    await inspectFile(target);
                    setStep(2);
                  })
                }
              >
                {t.next}
              </Button>
            </div>
          </FormSection>
        </Card>
      )}
      {step === 2 && inspection && (
        <>
          <Card title={t.steps[2]}>
            <FormSection>
              {bankTarget
                ? <p>Сопоставьте дату, сумму, счёт компании, номер документа и контрагента. Если направления нет в отдельной колонке, положительная сумма считается приходом, отрицательная — расходом.</p>
                : <><AIAvailabilityNotice availability={availability} /><p>{t.aiHint}</p></>}
              {inspection.template && (
                <p>
                  <Badge>{inspection.template}</Badge>
                </p>
              )}
              {!bankTarget && <div className="x14-actions">
                <Button
                  busy={!!jobId && ["queued", "running"].includes(job.data?.status ?? "queued")}
                  disabled={busy || !availability.available || !columns.some((c) => !c.field)}
                  onClick={() =>
                    void run(async () => {
                      const data = await response(
                        api.POST("/v3/imports/mapping", {
                          body: {
                            ...body(),
                            idempotency_key: crypto.randomUUID(),
                          },
                        }),
                      );
                      setJobId(data.id);
                      setMappingStarted(Date.now());
                    })
                  }
                >
                  {t.ai}
                </Button>
                {job.data?.status === "done" && (
                  <Button
                    onClick={() => {
                      setColumns(
                        remaining(columns, job.data!.result?.columns ?? []),
                      );
                      setJobId(undefined);
                    }}
                  >
                    {t.aiUse}
                  </Button>
                )}
              </div>}
              {jobId &&
                ["queued", "running"].includes(
                  job.data?.status ?? "queued",
                ) && (
                  <AiProgress
                    phase={aiPhase(job.data?.status ?? "queued")}
                    since={mappingStarted}
                    detail={t.aiPending}
                    expected={u22.ai.typical}
                  />
                )}
              {jobId && job.data?.status === "done" && (
                <AiProgress compact phase="done" detail={u22.ai.mappingReady} />
              )}
              <Failure error={job.error ?? job.data?.error} />
            </FormSection>
          </Card>
          {columns.map((column, i) => {
            const original = inspection.columns.find(
              (c) => c.column === column.column,
            )!;
            const field = fields.find((f) => f.key === column.field);
            const update = (change: Partial<Mapping>) =>
              setColumns(
                columns.map((c, n) => (n === i ? { ...c, ...change } : c)),
              );
            const transform = column.transform ?? defaultTransform;
            return (
              <Card
                key={column.column}
                title={`${column.column} · ${original.label}`}
              >
                <FormSection>
                  <p className="x14-samples">
                    <strong>{t.samples}: </strong>
                    {original.samples.join(" · ") || t.empty}
                  </p>
                  <Select
                    label={t.field}
                    value={column.field ?? ""}
                    options={[
                      { value: "", label: t.skip },
                      ...fields.map((f) => ({
                        value: f.key,
                        label: `${f.label} · ${f.type}${f.required ? " *" : ""}`,
                      })),
                      ...(target === "tables"
                        ? [
                            {
                              value: `column_${column.column.toLowerCase()}`,
                              label: original.label,
                            },
                          ]
                        : []),
                    ]}
                    onChange={(field) => update({ field: field || null })}
                  />
                  <p className="muted">
                    {field?.required && `${t.required} · `}
                    {t.confidence}: {Math.round((column.confidence ?? 0) * 100)}{" "}
                    % · {column.why}
                  </p>
                  {field?.type === "number" && (
                    <div className="x14-transforms">
                      <Select
                        label={t.decimal}
                        value={transform.decimal ?? ","}
                        options={[
                          { value: ",", label: "," },
                          { value: ".", label: "." },
                        ]}
                        onChange={(v) =>
                          update({
                            transform: {
                              ...transform,
                              decimal: v as "," | ".",
                            },
                          })
                        }
                      />
                      <Select
                        label={t.multiplier}
                        value={String(transform.multiplier ?? 1)}
                        options={[0.001, 1, 100, 1000, 1000000].map((v) => ({
                          value: String(v),
                          label:
                            v === 1
                              ? t.rubles
                              : v === 1000
                                ? t.thousand
                                : `×${v}`,
                        }))}
                        onChange={(v) =>
                          update({
                            transform: {
                              ...transform,
                              multiplier: Number(v) as 1 | 1000,
                            },
                          })
                        }
                      />
                      <Select
                        label={t.sign}
                        value={String(transform.sign ?? 1)}
                        options={[
                          { value: "1", label: t.positive },
                          { value: "-1", label: t.negative },
                        ]}
                        onChange={(v) =>
                          update({
                            transform: {
                              ...transform,
                              sign: Number(v) as 1 | -1,
                            },
                          })
                        }
                      />
                    </div>
                  )}
                  {field?.type === "date" && (
                    <Select
                      label={t.date}
                      value={transform.date_format ?? "auto"}
                      options={[
                        "auto",
                        "%d.%m.%Y",
                        "%d/%m/%Y",
                        "%Y-%m-%d",
                        "excel",
                      ].map((value) => ({
                        value,
                        label: value === "auto" ? t.auto : value,
                      }))}
                      onChange={(v) =>
                        update({
                          transform: { ...transform, date_format: v as "auto" },
                        })
                      }
                    />
                  )}
                </FormSection>
              </Card>
            );
          })}
          {target === "warehouse" && (
            <Card title={t.asOf}>
              <FormSection>
                <Input
                  label={t.asOf}
                  hint="Укажите день, на который склад зафиксировал остатки в файле."
                  type="date"
                  value={asOf}
                  onChange={(e) => setAsOf(e.target.value)}
                />
                <p>{t.stockWarning}</p>
              </FormSection>
            </Card>
          )}
          {!complete(columns, fields, target) && <p role="status">{target === "procurement" ? quickInput.procurementMapping : t.missing}</p>}
          <div className="x14-actions">
            <Button onClick={() => setStep(1)}>{t.back}</Button>
            <Button
              variant="primary"
              disabled={busy || !complete(columns, fields, target)}
              onClick={() => void run(preview)}
            >
              {t.preview}
            </Button>
          </div>
        </>
      )}
      {step === 3 && review && (
        <>
          <Card title={t.preview}>
            <FormSection>
              <div className="x14-actions">
                {bankTarget ? (
                  <>
                    <Badge>{bank.new}: {text(review.preview.new)}</Badge>
                    <Badge>{bank.existing}: {text(review.preview.existing)}</Badge>
                    <Badge>{bank.unclear}: {text(review.preview.unclear)}</Badge>
                  </>
                ) : (
                  <>
                {Object.entries(t.states).map(([value, label]) => (
                  <Badge key={value}>
                    {label}:{" "}
                    {review.rows.filter((r) => r.status === value).length}
                  </Badge>
                ))}
                  </>
                )}
              </div>
              {bankTarget && review.preview.applied === true && <p>{bank.applied}</p>}
              {bankTarget && review.rows.length === 0 && <p>{bank.empty}</p>}
              {bankTarget && review.errors.length > 0 && <p>{bank.skipped}</p>}
              {review.rows.length > 0 && (
                <Table
                  label={t.preview}
                  headings={[t.row, t.values, t.status, t.reasons]}
                >
                  {review.rows.slice(0, 200).map((r, i) => (
                    <tr key={i}>
                      <td>{text(r.row)}</td>
                      <td>
                        <dl className="x14-values">
                          {Object.entries(record(r.values)).map(
                            ([key, value]) => {
                              const field = fields.find((f) => f.key === key);
                              return (
                                <div key={key}>
                                  <dt>{field?.label ?? key}</dt>
                                  <dd>
                                    {value == null || value === ""
                                      ? t.empty
                                      : key.includes("₽") ||
                                          ["cost", "price", "amount"].includes(
                                            key,
                                          )
                                        ? money(Number(value))
                                        : field?.type === "date" || key === "Дата операции"
                                          ? date(String(value))
                                          : text(value)}
                                  </dd>
                                </div>
                              );
                            },
                          )}
                        </dl>
                      </td>
                      <td>
                        {bankTarget
                          ? r.status === "unchanged" ? bank.existing : r.status === "errors" ? bank.unclear : bank.new
                          : t.states[r.status as keyof typeof t.states] ?? text(r.status)}
                      </td>
                      <td>
                        {reasons(r.reasons)
                          .map((r) =>
                            typeof r === "string" ? r : JSON.stringify(r),
                          )
                          .join(" · ")}
                      </td>
                    </tr>
                  ))}
                </Table>
              )}
              {!bankTarget && review.errors.map((r, i) => (
                <p key={i} role="alert">
                  {r.row ? `${t.row} ${text(r.row)}: ` : ""}
                  {text(r.reason)}
                </p>
              ))}
              {!bankTarget && (review.errors.length > 0 ||
                review.dictionary_values.length > 0) && (
                <Button
                  disabled={busy}
                  onClick={() =>
                    void run(async () => {
                      const exported = await response(
                        api.POST("/v3/imports/errors", { body: body() }),
                      );
                      downloadWorkbook({
                        filename: exported.filename,
                        content_base64: exported.content_base64,
                      });
                    })
                  }
                >
                  {t.errorFile}
                </Button>
              )}
              {target === "products" &&
                productSelections.map((s, i) => (
                  <Select
                    key={s.row}
                    label={`${t.row} ${s.row} · ${t.productMode}`}
                    value={s.mode}
                    options={Object.entries(t.productModes)
                      .filter(([v]) =>
                        s.sku_id
                          ? v !== "create"
                          : ["create", "skip"].includes(v),
                      )
                      .map(([value, label]) => ({ value, label }))}
                    onChange={(mode) =>
                      setProductSelections(
                        productSelections.map((s, n) =>
                          n === i
                            ? { ...s, mode: mode as Selection["mode"] }
                            : s,
                        ),
                      )
                    }
                  />
                ))}
            </FormSection>
          </Card>
          {review.dictionary_values.map((v) => {
            const kind = v.kind as "cash" | "brands" | "categories",
              value = text(v.value),
              entries = dictionaries.data?.[kind];
            return (
              <Card key={`${kind}:${value}`} title={`${t.newValue}: ${value}`}>
                <FormSection>
                  <Select
                    label={t.existing}
                    value={resolutions?.[kind]?.[value] ?? ""}
                    options={[
                      { value: "", label: t.existing },
                      ...(entries?.items ?? [])
                        .filter((x) => !x.archived)
                        .map((x) => ({ value: x.key, label: x.name })),
                    ]}
                    onChange={(key) =>
                      setResolutions({
                        ...resolutions,
                        [kind]: { ...resolutions?.[kind], [value]: key },
                      })
                    }
                  />
                  {entries?.can_write && (
                    <Button
                      disabled={busy}
                      onClick={() =>
                        void run(async () => {
                          await response(
                            api.POST("/v3/dictionaries/{kind}", {
                              params: { path: { kind } },
                              body: { name: value, kind: "opex" },
                            }),
                          );
                          await dictionaries.refetch();
                        })
                      }
                    >
                      {t.add}
                    </Button>
                  )}
                </FormSection>
              </Card>
            );
          })}
          {review.dictionary_values.length > 0 && (
            <State query={dictionaries} />
          )}
          {review.dictionary_values.length > 0 && (
            <Button disabled={busy} onClick={() => void run(preview)}>
              {t.retryPreview}
            </Button>
          )}
          {review.can_apply && (
            <Card title={t.apply}>
              <FormSection>
                {target === "costs" && (
                  <>
                    <Input
                      label={t.effective}
                      type="date"
                      value={asOf}
                      onChange={(e) => setAsOf(e.target.value)}
                    />
                    <Input
                      label={t.note}
                      value={note}
                      onChange={(e) => setNote(e.target.value)}
                    />
                  </>
                )}
                {target === "tables" && (
                  <Input
                    label={t.name}
                    value={name || source?.filename || ""}
                    onChange={(e) => setName(e.target.value)}
                  />
                )}
                {target === "warehouse" && <p>{t.stockWarning}</p>}
                {target === "procurement" && error instanceof ApiError && error.status === 409 && (
                  <Button disabled={busy} onClick={() => void run(preview)}>{quickInput.retryImport}</Button>
                )}
                <label className="x14-confirm">
                  <Checkbox
                    label={t.confirm}
                    checked={confirmed}
                    onChange={setConfirmed}
                  />
                  <span>{t.confirm}</span>
                </label>
                <Button
                  variant="primary"
                  disabled={
                    busy ||
                    !confirmed ||
                    (target === "procurement" && error instanceof ApiError && error.status === 409) ||
                    (target === "costs" && note.trim().length < 3)
                  }
                  onClick={() => void run(apply)}
                >
                  {t.apply}
                </Button>
              </FormSection>
            </Card>
          )}
          <Button
            disabled={busy}
            onClick={() => {
              setReview(undefined);
              setStep(2);
            }}
          >
            {t.back}
          </Button>
        </>
      )}
      {step === 4 && (
        <Card title={t.saved}>
          <FormSection>
            {bankTarget && bankOutcome && <p role="status">
              Проведено операций: {bankOutcome.created}. Выплат сверено: {bankOutcome.matched}. Требуют проверки: {bankOutcome.unclear}.
            </p>}
            <a href={review?.history}>{target === "procurement" ? quickInput.returnParameters : t.history}</a>
            <Input
              label={t.templateName}
              value={templateName}
              onChange={(e) => setTemplateName(e.target.value)}
            />
            <Button
              disabled={busy || !templateName.trim() || templateSaved}
              onClick={() => void run(saveTemplate)}
            >
              {templateSaved ? t.templateSaved : t.saveTemplate}
            </Button>
            <Button
              onClick={() => {
                setStep(0);
                setSource(undefined);
                setInspection(undefined);
                setReview(undefined);
                setConfirmed(false);
                setTemplateSaved(false);
              }}
            >
              {t.newImport}
            </Button>
          </FormSection>
        </Card>
      )}
      {me.permissions.includes("catalog.write") &&
        (initialTarget === "products" ||
          (step === 4 && target === "products")) && <CatalogHistory />}
    </div>
  );
}
