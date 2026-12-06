import { ImportLaunch } from "../imports/Wizard";
import BankStatements from "./BankStatements";
import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import type { components } from "../../api/schema";
import type { Me } from "../../shell/model";
import { Button, Card, Checkbox, Input, Toolbar } from "../../ui/primitives";
import { Dialog } from "../../ui/overlays";
import { date } from "../../lib/format";
import { f } from "./copy";
import { inputCopy as t } from "./inputCopy";
import { readFile } from "./InputShared";
import { list, record, response, text, type Data } from "./model";
import {
  Failure,
  financeKey,
  NoData,
  State,
  Table,
  useWrite,
  Value,
} from "./shared";
export default function Imports({
  me,
  dictionary,
}: {
  me: Me;
  dictionary: components["schemas"]["FinanceDictionary"];
}) {
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<Data | null>(null);
  const history = useQuery({
    queryKey: [...financeKey, "imports"],
    queryFn: () => response(api.GET("/v3/finance/imports")),
  });
  const inspect = useWrite(
    (id: string) =>
      response(
        api.GET("/v3/finance/imports/{identity}", {
          params: { path: { identity: id } },
        }),
      ),
    setPreview,
  );
  const check = useWrite(
    async () =>
      response(
        api.POST("/v3/finance/imports/preview", {
          body: await readFile(file!),
        }),
      ),
    setPreview,
  );
  const apply = useWrite(
    () =>
      response(
        api.POST("/v3/finance/imports/{identity}/apply", {
          params: { path: { identity: text(preview!.id) } },
          body: { version: Number(preview!.version) },
        }),
      ),
    () => setPreview(null),
  );
  const write = me.permissions.includes("finance.write");
  return (
    <>
      <BankStatements writable={write} />
      <Card title={t.imports}>
        <p className="muted">{t.importHint}</p>
        {write && (
          <Toolbar>
        <ImportLaunch target="cash" />
            <Input
              label={t.file}
              type="file"
              accept=".xlsx,.csv,.xls"
              onChange={(e) => {
                setFile(e.target.files?.[0] || null);
                setPreview(null);
              }}
            />
            <Button
              disabled={!file || check.isPending}
              onClick={() => check.mutate(undefined)}
            >
              {t.preview}
            </Button>
          </Toolbar>
        )}
        <Failure error={check.error || inspect.error} />
        <State query={history} />
        {history.data?.items.length === 0 && <NoData />}
        {history.data?.items.map((r) => (
          <p key={text(r.id)}>
            <Button className="p6-import-name" onClick={() => inspect.mutate(text(r.id))}>
              {text(r.name)} · {r.applied ? f.applied : f.notApplied}
            </Button>
          </p>
        ))}
        <Dialog
          open={!!preview}
          onOpenChange={(v) => {
            if (!v) setPreview(null);
          }}
          title={f.preview}
          description={t.importHint}
        >
          {preview && (
            <>
              <p>
                {t.added}:{" "}
                {Math.max(
                  0,
                  Number(preview.operations) - Number(preview.already_imported),
                )}{" "}
                · {t.matched}: {text(preview.already_imported)} · {t.errors}:{" "}
                {text(preview.invalid_rows)}
              </p>
              {!dictionary.payroll_access && <p>{f.payrollHint}</p>}
              {list(preview.rows).length > 0 && (
                <Table tableId="finance.imports.1"
                  caption={f.preview}
                  headings={[f.date, f.category, f.amount, f.status]}
                >
                  {list(preview.rows).map((r, i) => (
                    <tr key={i}>
                      <td>{r.paid_on ? date(text(r.paid_on)) : f.unknown}</td>
                      <td>{text(r.category)}</td>
                      <td>
                        <Value value={r.amount} />
                      </td>
                      <td>
                        {r.existing_id
                          ? t.matched
                          : list(r.issues).length
                            ? f.needsReview
                            : t.added}
                      </td>
                    </tr>
                  ))}
                </Table>
              )}
              {list(preview.issues).length > 0 && (
                <ul>
                  {list(preview.issues).map((r, i) => (
                    <li key={i}>
                      {text(r.sheet)} · {text(r.line)} · {f.needsReview}
                    </li>
                  ))}
                </ul>
              )}
              <Failure error={apply.error} />
              {write && !preview.applied && (
                <Button
                  variant="primary"
                  disabled={apply.isPending}
                  onClick={() => apply.mutate(undefined)}
                >
                  {t.apply}
                </Button>
              )}
            </>
          )}
        </Dialog>
      </Card>
      <LinkedSources me={me} payroll={dictionary.payroll_access} />
    </>
  );
}
function LinkedSources({ me, payroll }: { me: Me; payroll: boolean }) {
  const [url, setUrl] = useState("");
  const [name, setName] = useState("");
  const [run, setRun] = useState<Data | null>(null);
  const [selected, setSelected] = useState<string[]>([]);
  const linkedRun = new URLSearchParams(location.search).get("run");
  const linkedPreview = useQuery({
    queryKey: [...financeKey, "linked-source-preview", linkedRun],
    enabled: !!linkedRun && payroll,
    queryFn: () => response(api.GET("/v3/finance/source-runs/{identity}/preview", {params: {path: {identity: linkedRun!}}})),
  });
  useEffect(() => { if (linkedPreview.data) {setRun(linkedPreview.data); setSelected([]);} }, [linkedPreview.data]);
  const [key, setKey] = useState(() => crypto.randomUUID());
  const sources = useQuery({
    queryKey: [...financeKey, "sources"],
    queryFn: () => response(api.GET("/v3/finance/sources")),
  });
  const create = useWrite(
    () =>
      response(
        api.POST("/v3/finance/sources", {
          body: { url, name, private: true, profile: "team_finance_v1" },
        }),
      ),
    () => {
      setUrl("");
      setName("");
    },
  );
  const sync = useWrite((r: Data) =>
    response(
      api.POST("/v3/finance/sources/{identity}/sync", {
        params: { path: { identity: text(r.id) } },
        body: { version: Number(r.version), request_key: crypto.randomUUID() },
      }),
    ),
  );
  const inspect = useWrite(
    (id: string) =>
      response(
        api.GET("/v3/finance/source-runs/{identity}/preview", {
          params: { path: { identity: id } },
        }),
      ),
    (data) => {
      setRun(data);
      setSelected([]);
      setKey(crypto.randomUUID());
    },
  );
  const apply = useWrite(
    ({ rows, activate, requestKey }: { rows: string[]; activate: boolean; requestKey: string }) =>
      response(
        api.POST("/v3/finance/source-runs/{identity}/apply", {
          params: { path: { identity: text(run!.id) } },
          body: {
            source_version: Number(run!.source_version),
            preview_hash: text(run!.preview_hash),
            selected_rows: rows,
            activate,
            request_key: requestKey,
          },
        }),
      ),
    () => setRun(null),
  );
  const write = me.permissions.includes("finance.write") && payroll;
  const removedPlans = selectedRemovedPlans(list(run?.rows), selected);
  return (
    <Card title={f.sheets}>
      {write ? (
        <div className="p6-editor">
          <Input
            label={t.sourceName}
            value={name}
            onChange={(e) => setName(e.target.value)}
            maxLength={200}
          />
          <Input
            label={t.url}
            value={url}
            onChange={(e) => setUrl(e.target.value)}
            type="url"
          />
          <Button
            disabled={
              create.isPending ||
              name.trim().length < 3 ||
              !url.startsWith("https://docs.google.com/spreadsheets/")
            }
            onClick={() => create.mutate(undefined)}
          >
            {t.source}
          </Button>
        </div>
      ) : (
        <p>{f.payrollHint}</p>
      )}
      <State query={sources} />
      <Failure error={create.error || sync.error || inspect.error} />
      {sync.isSuccess && <p role="status">{t.queued}</p>}
      {sources.data?.items.length === 0 && (
        <NoData reason={f.sourceUnavailable} />
      )}
      {sources.data?.items.map((r) => (
        <div className="row-between" key={text(r.id)}>
          <span>
            {text(r.name)} ·{" "}
            {t.sourceStatuses[r.status as keyof typeof t.sourceStatuses] ||
              f.needsReview}
          </span>
          {write && (
            <Button disabled={sync.isPending} onClick={() => sync.mutate(r)}>
              {t.queue}
            </Button>
          )}
          {typeof r.latest_run_id === "string" && (
            <Button onClick={() => inspect.mutate(text(r.latest_run_id))}>
              {f.preview}
            </Button>
          )}
        </div>
      ))}
      <Dialog
        open={!!run}
        onOpenChange={(v) => {
          if (!v) setRun(null);
        }}
        title={t.sourcePreview}
        description={t.importHint}
      >
        {run && (
          <>
            <Table tableId="finance.imports.2"
              caption={t.sourceRows}
              headings={[t.selectRow, f.before, f.after, f.status]}
            >
              {list(run.rows).map((r, index) => (
                <tr key={text(r.id)}>
                  <td>
                    {write && r.can_apply === true && (
                      <Checkbox
                        label={`${t.selectRow} ${index + 1}`}
                        checked={selected.includes(text(r.id))}
                        onChange={(v) =>
                          setSelected(
                            v
                              ? [...selected, text(r.id)]
                              : selected.filter((id) => id !== r.id),
                          )
                        }
                      />
                    )}
                  </td>
                  <td>
                    <Value value={record(r.before).amount} />
                    {isRemovedPlan(r) && (
                      <div className="muted small">{t.removedPlan}
                        {typeof record(record(r.after).source).article_label === "string" &&
                          ` · ${text(record(record(r.after).source).article_label)}`}
                      </div>
                    )}
                  </td>
                  <td>
                    <Value value={record(r.after).amount} />
                  </td>
                  <td>
                    {t.sourceActions[
                      r.action as keyof typeof t.sourceActions
                    ] || f.needsReview}{" "}
                    {r.reason
                      ? t.sourceReasons[
                          r.reason as keyof typeof t.sourceReasons
                        ] || f.needsReview
                      : ""}
                  </td>
                </tr>
              ))}
            </Table>
            <Failure error={apply.error} />
            {write && (
              <Button
                disabled={
                  apply.isPending || !selected.length || run.stale === true
                }
                onClick={() => apply.mutate({ rows: selected, activate: true, requestKey: key })}
              >
                {t.acceptSource}
              </Button>
            )}
            {write && removedPlans.length > 0 && (
              <Button disabled={apply.isPending || run.stale === true}
                onClick={() => apply.mutate({ rows: removedPlans, activate: false, requestKey: key })}>
                {t.confirmRemovedPlans} ({removedPlans.length})
              </Button>
            )}
          </>
        )}
      </Dialog>
    </Card>
  );
}

export function selectedRemovedPlans(rows: Data[], selected: string[]) {
  const ids = new Set(selected);
  return rows.filter((row) => row.can_apply === true && isRemovedPlan(row) && ids.has(text(row.id))).map((row) => text(row.id));
}

function isRemovedPlan(row: Data) {
  const before = record(row.before);
  return row.reason === "missing_from_source" &&
    (row.target_type === "plan" || before.planned === true || before.purpose === "plan");
}
