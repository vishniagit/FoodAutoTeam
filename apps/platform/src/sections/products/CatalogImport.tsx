import { DrillLink } from "../../experience/Navigation";
import { matrix } from "./matrix-copy";
import { blockTitle, layoutCopy } from "../../experience/layout-copy";
import { ScreenLayout, ScreenBlock } from "../../experience/ScreenLayout";
import { layoutCopy as l1 } from "../../i18n/layout";
import { TableRows } from "../../ui/TableRows";
import { useState } from "react";
import { toast } from "sonner";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import type { components } from "../../api/schema";
import type { Me } from "../../shell/model";
import {
  Button,
  Card,
  Input,
  Select,
  Toolbar,
  EmptyState,
  FormSection,
} from "../../ui/primitives";
import { QueryState } from "../../shell/Screens";
import { c } from "./catalog-copy";
import {
  catalogResult,
  download,
  initialMode,
  readFile,
} from "./catalog-model";
import { useCatalogMutation } from "./catalog-shared";
import { date } from "../../lib/format";
import "./catalog.css";
type Preview = components["schemas"]["ImportPreview"];
type Selection =
  components["schemas"]["apps__api__domains__sku_matrix__Selection"];
export function CatalogImport({ me }: { me: Me }) {
  const [file, setFile] = useState<File | null>(null);
  const [encoded, setEncoded] = useState("");
  const [sheets, setSheets] = useState<string[]>([]);
  const [sheet, setSheet] = useState("");
  const [headers, setHeaders] = useState<string[]>([]);
  const [header, setHeader] = useState(1);
  const [mapping, setMapping] = useState<Record<string, string>>({});
  const [linkColumns, setLinkColumns] = useState<Record<string, string>>({});
  const [preview, setPreview] = useState<Preview | null>(null);
  const [outcome, setOutcome] = useState<
    components["schemas"]["CatalogImportResult"] | null
  >(null);
  const [selections, setSelections] = useState<Record<number, Selection>>({});
  const [reason, setReason] = useState("");
  const [request, setRequest] = useState(crypto.randomUUID());
  const [filter, setFilter] = useState("all");
  const write = me.permissions.includes("catalog.write");
  const columns = useQuery({
    queryKey: ["platform", "products", "catalog", "import-columns"],
    enabled: write,
    staleTime: 10 * 60_000,
    queryFn: () =>
      catalogResult(api.GET("/v3/products/catalog/import/columns")),
  });
  const accounts = useQuery({
    queryKey: ["platform", "products", "catalog", "import-accounts"],
    enabled: write,
    staleTime: 10 * 60_000,
    queryFn: () =>
      catalogResult(api.GET("/v3/products/catalog/import/accounts")),
  });
  const history = useQuery({
    queryKey: ["platform", "products", "catalog", "import-history"],
    enabled: write,
    queryFn: () =>
      catalogResult(api.GET("/v3/products/catalog/import/history")),
  });
  const [cursor, setCursor] = useState<string | undefined>();
  const defects = useQuery({
    queryKey: ["platform", "products", "catalog", "defects", cursor],
    queryFn: () =>
      catalogResult(
        api.GET("/v3/products/catalog/import/defects", {
          params: { query: { cursor } },
        }),
      ),
  });
  const body = () => ({
    xlsx_base64: encoded,
    sheet_name: sheet,
    header_row: header,
    mapping,
    links: (accounts.data ?? [])
      .filter((account) => linkColumns[account.id])
      .map((account) => ({
        system: account.system,
        account_id: account.id,
        column: linkColumns[account.id],
      })),
  });
  function reset() {
    setOutcome(null);
    setPreview(null);
    setSelections({});
    setRequest(crypto.randomUUID());
  }
  const template = useCatalogMutation(async () =>
    download(
      await catalogResult(api.GET("/v3/products/catalog/import/template")),
    ),
  );
  const inspect = useCatalogMutation(async () => {
    const data = encoded || (await readFile(file!));
    setEncoded(data);
    const result = await catalogResult(
      api.POST("/v3/products/catalog/import/inspect", {
        body: {
          xlsx_base64: data,
          sheet_name: sheet || null,
          header_row: header,
        },
      }),
    );
    setSheets(result.sheets);
    const chosen = sheet || result.sheets[0];
    setSheet(chosen);
    const details = !sheet
      ? await catalogResult(
          api.POST("/v3/products/catalog/import/inspect", {
            body: { xlsx_base64: data, sheet_name: chosen, header_row: header },
          }),
        )
      : result;
    setHeaders(details.headers);
    setMapping(
      Object.fromEntries(
        (columns.data?.columns ?? [])
          .filter((col) => details.headers.includes(col.label))
          .map((col) => [col.key, col.label]),
      ),
    );
    reset();
  });
  const check = useCatalogMutation(async () => {
    const value = await catalogResult(
      api.POST("/v3/products/catalog/import/preview", { body: body() }),
    );
    setOutcome(null);
    setPreview(value);
    setSelections(
      Object.fromEntries(
        value.rows.map((row) => [
          row.row,
          {
            row: row.row,
            mode: initialMode(row),
            sku_id: (
              row.candidates.find((candidate) =>
                candidate.reasons.some((reason) =>
                  ["exact_ean", "exact_internal_code"].includes(reason),
                ),
              ) ?? row.candidates[0]
            )?.sku_id,
            sku_version: (
              row.candidates.find((candidate) =>
                candidate.reasons.some((reason) =>
                  ["exact_ean", "exact_internal_code"].includes(reason),
                ),
              ) ?? row.candidates[0]
            )?.sku_version,
            reason: "",
          },
        ]),
      ),
    );
    setRequest(crypto.randomUUID());
  });
  const apply = useCatalogMutation(
    async () => {
      const value = await catalogResult(
        api.POST("/v3/products/catalog/import/apply", {
          body: {
            ...body(),
            source_sha256: preview!.source_sha256,
            catalog_hash: preview!.catalog_hash,
            idempotency_key: request,
            selections: Object.values(selections).map((row) => ({
              ...row,
              sku_id: ["create", "skip"].includes(row.mode) ? null : row.sku_id,
              sku_version: ["create", "skip"].includes(row.mode)
                ? null
                : row.sku_version,
              reason,
            })),
          },
        }),
      );
      if (!value.failed) reset();
      setOutcome(value);
      if (value.failed) toast.error(c.partial);
      else toast.success(c.imported);
      return value;
    },
    undefined,
    null,
  );
  const record = useCatalogMutation(async () =>
    catalogResult(
      api.POST("/v3/products/catalog/import/defects", {
        body: {
          ...body(),
          source_sha256: preview!.source_sha256,
          catalog_hash: preview!.catalog_hash,
          owner_role: "product_manager",
        },
      }),
    ),
  );
  const decision = useCatalogMutation(
    (row: {
      id: string;
      version: number;
      status: "resolved" | "dismissed";
      reason: string;
    }) =>
      catalogResult(
        api.PATCH("/v3/products/catalog/import/defects/{identity}", {
          params: { path: { identity: row.id } },
          body: {
            version: row.version,
            status: row.status,
            reason: row.reason,
          },
        }),
      ),
  );
  const mutationError =
    inspect.error ||
    check.error ||
    apply.error ||
    record.error ||
    decision.error;
  return (
    <ScreenLayout page="products:import" className="stack p15-catalog">
      {write && (
        <ScreenBlock
          id="details"
          title={blockTitle(c.imports, layoutCopy.details)}
        >
          <Card title={c.imports}>
          <Toolbar>
            <Button
              onClick={() => template.mutate()}
              disabled={template.isPending}
            >
              {c.template}
            </Button>
            <Input
              label={c.workbook}
              type="file"
              aria-describedby="catalog-import-purpose"
              disabled={
                inspect.isPending ||
                check.isPending ||
                apply.isPending ||
                record.isPending
              }
              accept=".xlsx"
              onChange={(e) => {
                setFile(e.target.files?.[0] ?? null);
                setEncoded("");
                setSheet("");
                setHeaders([]);
                setSheets([]);
                reset();
              }}
            />
            <Button
              onClick={() => inspect.mutate()}
              disabled={!file || inspect.isPending}
            >
              {c.inspect}
            </Button>
          </Toolbar>
          <p id="catalog-import-purpose" className="muted">
            {c.importHint} <DrillLink href="/products?tab=matrix" title={matrix.upload} />.
          </p>
          {sheets.length > 0 && (
            <>
              <FormSection title={c.filters}>
                <Select
                  label={c.sheet}
                  value={sheet}
                  onChange={(v) => {
                    setSheet(v);
                    setHeaders([]);
                    reset();
                  }}
                  options={sheets.map((s) => ({ value: s, label: s }))}
                />
                <Input
                  label={c.header}
                  type="number"
                  min={1}
                  max={1000}
                  value={header}
                  onChange={(e) => {
                    setHeader(Number(e.target.value));
                    setHeaders([]);
                    reset();
                  }}
                />
              </FormSection>
              <details>
                <summary>{c.filters}</summary>
                <FormSection title={c.filters}>
                  {columns.data?.columns.map((col) => (
                    <Select
                      key={col.key}
                      label={col.label}
                      value={mapping[col.key] ?? "none"}
                      options={[
                        { value: "none", label: c.noColumn },
                        ...headers.map((h) => ({ value: h, label: h })),
                      ]}
                      onChange={(v) => {
                        const next = { ...mapping };
                        if (v === "none") delete next[col.key];
                        else next[col.key] = v;
                        setMapping(next);
                        reset();
                      }}
                    />
                  ))}
                </FormSection>
                {accounts.data?.map((account) => (
                  <Select
                    key={account.id}
                    label={`${c.accountLink} ${account.name}`}
                    value={linkColumns[account.id] ?? "none"}
                    options={[
                      { value: "none", label: c.noColumn },
                      ...headers.map((h) => ({ value: h, label: h })),
                    ]}
                    onChange={(v) => {
                      setLinkColumns({
                        ...linkColumns,
                        [account.id]: v === "none" ? "" : v,
                      });
                      reset();
                    }}
                  />
                ))}
              </details>
              <p className="muted">{c.importNote}</p>
              <Button
                onClick={() => check.mutate()}
                disabled={
                  !headers.length ||
                  !Object.keys(mapping).length ||
                  check.isPending
                }
              >
                {c.preview}
              </Button>
            </>
          )}
          {mutationError && <p role="alert">{mutationError.message}</p>}
          {outcome && (
            <div role="status">
              <p>
                {c.new}: {outcome.created} · {c.changed}: {outcome.updated} ·{" "}
                {c.failedRows}: {outcome.failed}
              </p>
              {outcome.failed > 0 && <p>{c.partial}</p>}
              {outcome.rows
                .filter((row) => row.status === "error")
                .map((row) => (
                  <p key={row.row}>
                    {c.row} {row.row}: {row.message}
                  </p>
                ))}
            </div>
          )}
          {preview && (
            <>
              <Toolbar>
                <Select
                  label={c.mode}
                  value={filter}
                  onChange={setFilter}
                  options={[
                    { value: "all", label: c.preview },
                    { value: "create", label: c.new },
                    { value: "update", label: c.changed },
                    { value: "errors", label: c.errors },
                  ]}
                />
                <Button
                  disabled={record.isPending}
                  onClick={() => record.mutate()}
                >
                  {c.registerDefects}
                </Button>
              </Toolbar>
              <div className="table-scroll" tabIndex={0}>
                <TableRows tableId="products.import-preview" caption={c.imports}
                    headings={
                      <>
                        <tr>
                      <th>{c.row}</th>
                      <th>{c.target}</th>
                      <th>{c.mode}</th>
                      <th>{c.beforeAfter}</th>
                      <th>{c.errors}</th>
                    </tr>
                      </>
                    }
                  >
                    {preview.rows
                      .filter(
                        (r) =>
                          filter === "all" ||
                          (filter === "errors"
                            ? initialMode(r) === "skip"
                            : initialMode(r) ===
                              (filter === "update" ? "existing" : "create")),
                      )
                      .map((row) => (
                        <tr key={row.row}>
                          <td>{row.row}</td>
                          <td>
                            {row.facts.code} · {row.facts.name}
                            {row.candidates.length > 0 && (
                              <Select
                                label={`${c.target} ${row.row}`}
                                value={
                                  selections[row.row]?.sku_id ??
                                  row.candidates[0].sku_id
                                }
                                options={row.candidates.map((s) => ({
                                  value: s.sku_id,
                                  label: `${s.code} · ${s.name}`,
                                }))}
                                onChange={(id) => {
                                  const candidate = row.candidates.find(
                                    (s) => s.sku_id === id,
                                  )!;
                                  setSelections({
                                    ...selections,
                                    [row.row]: {
                                      ...selections[row.row],
                                      sku_id: id,
                                      sku_version: candidate.sku_version,
                                    },
                                  });
                                  setRequest(crypto.randomUUID());
                                }}
                              />
                            )}
                          </td>
                          <td>
                            <Select
                              label={`${c.mode} ${row.row}`}
                              value={selections[row.row]?.mode ?? "skip"}
                              options={[
                                { value: "skip", label: c.skip },
                                ...(!row.defects.length &&
                                !row.new_product_errors.length
                                  ? [{ value: "create", label: c.newSku }]
                                  : []),
                                ...(!row.defects.length && row.candidates.length
                                  ? [
                                      { value: "existing", label: c.existing },
                                      { value: "update", label: c.update },
                                    ]
                                  : []),
                              ]}
                              onChange={(mode) => {
                                setSelections({
                                  ...selections,
                                  [row.row]: {
                                    ...selections[row.row],
                                    mode: mode as Selection["mode"],
                                  },
                                });
                                setRequest(crypto.randomUUID());
                              }}
                            />
                          </td>
                          <td>
                            {row.candidates
                              .find(
                                (s) => s.sku_id === selections[row.row]?.sku_id,
                              )
                              ?.changes?.map((change, i) => (
                                <div key={i}>
                                  {String(change.field)}:{" "}
                                  {String(change.before ?? c.missing)} →{" "}
                                  {String(change.after)}
                                </div>
                              ))}
                          </td>
                          <td>
                            {[
                              ...row.defects,
                              ...(!row.candidates.length
                                ? row.new_product_errors
                                : []),
                            ].map((error, i) => (
                              <div key={i}>{String(error.message)}</div>
                            ))}
                          </td>
                        </tr>
                      ))}
                  </TableRows>
              </div>
              <Input
                label={c.reason}
                value={reason}
                minLength={3}
                onChange={(e) => {
                  setReason(e.target.value);
                  setRequest(crypto.randomUUID());
                }}
              />
              <Button
                disabled={
                  reason.trim().length < 3 ||
                  apply.isPending ||
                  !!outcome ||
                    Object.values(selections).every(
                      (row) => row.mode === "skip",
                    )
                  }
                onClick={() => apply.mutate()}
              >
                {c.apply}
              </Button>
            </>
          )}
        </Card>
        </ScreenBlock>
      )}
      {write && (
        <ScreenBlock
          id="details-1"
          title={blockTitle(c.importHistory, layoutCopy.details)}
        >
          <Card title={c.importHistory}>
          <QueryState
            pending={history.isPending}
            error={history.error}
            retry={() => void history.refetch()}
          />
          {history.data?.items.map((row) => (
            <p key={row.id}>
              {date(row.at)} · {c.row}: {row.rows} · {c.new}:{" "}
              {String(row.result.created ?? 0)} · {c.changed}:{" "}
              {String(row.result.updated ?? 0)}
            </p>
          ))}
          {history.data?.items.length === 0 && (
            <EmptyState
              title={l1.emptyImports}
              reason={c.noImports.replace(/^нет данных:\s*/i, "")}
              action={
                <Button onClick={() => void history.refetch()}>
                  {c.reload}
                </Button>
              }
            />
          )}
        </Card>
        </ScreenBlock>
      )}
      <ScreenBlock
        id="details-2"
        title={blockTitle(c.defects, layoutCopy.details)}
      >
        <Card title={c.defects}>
        <QueryState
          pending={defects.isPending}
          error={defects.error}
          retry={() => void defects.refetch()}
        />
        <div className="stack defect-list">
          {defects.data?.items.map((row) => (
            <DefectDecision
              key={`${row.id}:${row.version}`}
              row={row}
              write={write}
              busy={decision.isPending}
              correct={() => {
                const upload = document.querySelector<HTMLElement>(
                  ".p15-catalog .file-field",
                );
                upload?.scrollIntoView({ block: "center" });
                upload
                  ?.querySelector<HTMLButtonElement>("button")
                  ?.focus({ preventScroll: true });
              }}
              decide={(value) => decision.mutate(value)}
            />
          ))}
          {defects.data?.items.length === 0 && (
            <EmptyState
              title={l1.emptyDefects}
              reason={c.noDefects.replace(/^нет данных:\s*/i, "")}
              action={
                <Button onClick={() => void defects.refetch()}>
                  {c.reload}
                </Button>
              }
            />
          )}
        </div>
        {defects.data?.next_cursor && (
          <Button onClick={() => setCursor(defects.data!.next_cursor!)}>
            {c.next}
          </Button>
        )}
        {cursor && (
          <Button onClick={() => setCursor(undefined)}>{c.previous}</Button>
        )}
      </Card>
      </ScreenBlock>
    </ScreenLayout>
  );
}

export function DefectDecision({
  row,
  write,
  busy,
  decide,
  correct,
}: {
  row: {
    id: string;
    version: number;
    kind_title?: string;
    kind: string;
    status: string;
    row_number?: number | null;
    can_decide?: boolean;
    title?: string;
    reason?: string;
  };
  write: boolean;
  busy: boolean;
  correct?: () => void;
  decide: (value: {
    id: string;
    version: number;
    status: "resolved" | "dismissed";
    reason: string;
  }) => void;
}) {
  const [reason, setReason] = useState("");
  const [correcting, setCorrecting] = useState(false);
  return (
    <article className="defect-card">
      <h3>{row.title || row.kind_title || row.kind}</h3>
      {row.reason && <p>{row.reason}</p>}
      <p className="muted">
        {row.row_number != null ? `${c.row} ${row.row_number} · ` : ""}
        {row.status}
      </p>
      {write && row.can_decide && (
        <FormSection title={l1.decision}>
          <Input
            label={c.reason}
            hint={l1.reasonHint}
            value={reason}
            minLength={3}
            maxLength={950}
            onChange={(event) => setReason(event.target.value)}
          />
          <div className="form-actions">
            {[l1.accept, l1.correct, l1.ignore].map((action) => (
              <Button
                key={action}
                disabled={reason.trim().length < 3 || busy}
                onClick={() => {
                  if (action === l1.correct) {
                    setCorrecting(true);
                    correct?.();
                    return;
                  }
                  decide({
                    id: row.id,
                    version: row.version,
                    status: action === l1.ignore ? "dismissed" : "resolved",
                    reason: `${action}: ${reason.trim()}`,
                  });
                }}
              >
                {action}
              </Button>
            ))}
          </div>
        </FormSection>
      )}
      {correcting && <p role="status">{l1.correctHint}</p>}
    </article>
  );
}
