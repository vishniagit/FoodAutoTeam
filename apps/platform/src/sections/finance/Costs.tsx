import { FieldHelp } from "../../help/FieldHelp";
import { useScreenParams } from "../../experience/Navigation";
import { quickInput as t } from "../../i18n/in1-copy";
import { InputAction, InputTemplate } from "../../ui/QuickInputActions";
import { fieldHelp } from "../../help/field-copy";
import { effectiveRoles } from "../../shell/model";
import { blockTitle, layoutCopy } from "../../experience/layout-copy";
import { ScreenLayout, ScreenBlock } from "../../experience/ScreenLayout";
import PeriodPicker from "../../ui/PeriodPicker";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import type { components } from "../../api/schema";
import type { Me } from "../../shell/model";
import {
  Badge,
  Button,
  Card,
  Checkbox,
  Input,
  Select,
} from "../../ui/primitives";
import { Dialog } from "../../ui/overlays";
import { date } from "../../lib/format";
import { f } from "./copy";
import { eligibleCodes, record, response, text, type Data } from "./model";
import {
  Failure,
  financeKey,
  NoData,
  State,
  Table,
  useWrite,
  Value,
} from "./shared";
import { CostEditor, CostImport } from "./CostInput";
type Detail = components["schemas"]["TableDetail"];
type Mapping = components["schemas"]["CostBinding"]["columns"];
type Preview = components["schemas"]["CostPreviewOut"];
const roles = Object.keys(f.roles) as (keyof typeof f.roles)[];
export default function Costs({ me }: { me: Me }) {
  const query = useQuery({
    queryKey: [...financeKey, "costs"],
    queryFn: () => response(api.GET("/v3/costs")),
  });
  const initialMissing = useScreenParams().get("missing") === "true";
  const [missingOverride, setMissing] = useState<{ initial: boolean; value: boolean }>();
  const missing = missingOverride?.initial === initialMissing ? missingOverride.value : initialMissing;
  const writable = me.permissions.includes("finance.write");
  const [search, setSearch] = useState("");
  const rows = query.data?.items.filter((r) =>
    (!missing || r.state === "missing") && `${r.code} ${r.name}`
      .toLocaleLowerCase("ru")
      .includes(search.toLocaleLowerCase("ru")),
  );
  return (
    <ScreenLayout page="finance:costs">
      <>
      <div className="toolbar in1-controls">
        <Input
          label={f.search}
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
        <Checkbox showLabel label={t.missingCosts} checked={missing} onChange={(value) => setMissing({ initial: initialMissing, value })} />
        <span className="grow" />
        {query.data && (
          <Badge tone={query.data.missing ? "warning" : "success"}>
            {f.missing}: {query.data.missing}
          </Badge>
        )}
      </div>
      {writable && <div className="toolbar in1-controls"><InputTemplate target="costs" /><InputAction target="costs" /></div>}
      <State query={query} />
      {query.data && (
          <ScreenBlock
            id="details"
            title={blockTitle(f.cost, layoutCopy.details)}
          >
            <Card title={f.cost}>
            <div className="field-label-with-help">
              <span>{f.unitCost}</span>
              <FieldHelp title={f.unitCost} text={fieldHelp.cost} />
            </div>
          {rows?.length ? (
            <Table tableId="finance.costs.1"
              caption={f.cost}
              headings={[
                f.code,
                f.name,
                f.unitCost,
                f.effective,
                f.status,
                f.history,
              ]}
            >
              {rows.map((r) => (
                <tr key={r.id}>
                  <th scope="row">{r.code}</th>
                  <td>{r.name}</td>
                  <td className="numeric">
                    <Value value={r.cost} reason={r.reason || undefined} />
                  </td>
                  <td>
                    {r.cost_since ? (
                      date(r.cost_since)
                    ) : (
                      <span
                        className="muted"
                        title={r.reason || f.missingReason}
                      >
                        {f.unknown}
                      </span>
                    )}
                  </td>
                  <td>
                    <Badge
                      tone={r.state === "confirmed" ? "success" : "warning"}
                    >
                      {f.costStates[r.state]}
                    </Badge>
                  </td>
                  <td>
                    <CostEditor row={r} me={me} />
                  </td>
                </tr>
              ))}
            </Table>
          ) : (
            <NoData reason={missing && query.data.missing === 0 ? "У всех товаров указана себестоимость. Снимите фильтр, чтобы увидеть значения." : "По запросу нет товаров. Сбросьте поиск или измените фильтр."} />
          )}
        </Card>
          </ScreenBlock>
        )}
      <CostImport me={me} />
      <Binding me={me} />
    </>
    </ScreenLayout>
  );
}
function Binding({ me }: { me: Me }) {
  const tables = useQuery({
    queryKey: [...financeKey, "tables"],
    queryFn: () => response(api.GET("/v3/tables")),
    enabled: me.permissions.includes("tables.read"),
  });
  const [id, setId] = useState("");
  const detail = useQuery({
    queryKey: [...financeKey, "table", id],
    queryFn: () =>
      response(
        api.GET("/v3/tables/{identity}", {
          params: { path: { identity: id } },
        }),
      ),
    enabled: !!id,
  });
  const items =
    tables.data?.items.filter((t) => t.source_kind === "user") || [];
  if (!me.permissions.includes("tables.read"))
    return (
      <Card title={f.tableSource}>
        <p>{f.readonly}</p>
      </Card>
    );
  return (
    <Card title={f.tableSource}>
      <State query={tables} />
      {tables.data &&
        (items.length ? (
          <Select
            label={f.table}
            value={id}
            options={items.map((t) => ({ value: t.id, label: t.name }))}
            onChange={setId}
          />
        ) : (
          <NoData reason={f.tableMissing} />
        ))}
      {id && <State query={detail} />}
      {detail.data && (
        <MappingEditor
          key={`${id}:${detail.data.version}`}
          table={detail.data}
          me={me}
        />
      )}
    </Card>
  );
}
function MappingEditor({ table, me }: { table: Detail; me: Me }) {
  const [mapping, setMapping] = useState<Mapping>(() => {
    const stored = record(record(table.binding).columns);
    return Object.fromEntries(
      roles.map((role) => [role, text(stored[role], "")]),
    ) as Mapping;
  });
  const [effective, setEffective] = useState(() =>
    new Date().toISOString().slice(0, 10),
  );
  const [preview, setPreview] = useState<{ data: Preview; key: string } | null>(
    null,
  );
  const [selected, setSelected] = useState<string[]>([]);
  const [confirm, setConfirm] = useState(false);
  const [note, setNote] = useState("");
  const [applied, setApplied] = useState<number | null>(null);
  const writable =
    me.permissions.includes("finance.write") &&
    me.permissions.includes("tables.write") &&
    (table.owner === me.id ||
      effectiveRoles(me).includes("admin") ||
      effectiveRoles(me).some((r) => table.acl?.write?.includes(r)));
  const mappingValid =
    new Set(roles.map((role) => mapping[role])).size === roles.length &&
    roles.every(
      (role) =>
        mapping[role] &&
        table.columns.some(
          (c) =>
            c.key === mapping[role] &&
            c.type ===
              (role === "confirmed"
                ? "checkbox"
                : role === "sku"
                  ? "text"
                  : "money"),
        ),
    );
  const stored = record(record(table.binding).columns);
  const bound =
    record(table.binding).target === "product_costs" &&
    roles.every((role) => mapping[role] === stored[role]);
  const bind = useWrite(
    () =>
      response(
        api.PUT("/v3/tables/{identity}/binding", {
          params: { path: { identity: table.id } },
          body: {
            version: table.version,
            columns: mapping,
            target: "product_costs",
          },
        }),
      ),
    () => {
      setPreview(null);
    },
  );
  const check = useWrite(
    () =>
      response(
        api.POST("/v3/tables/{identity}/binding/preview", {
          params: { path: { identity: table.id } },
          body: { effective_on: effective },
        }),
      ),
    (data) => {
      setPreview({ data, key: crypto.randomUUID() });
      setSelected(eligibleCodes(data.items));
      setApplied(null);
    },
  );
  const apply = useWrite(
    () =>
      response(
        api.POST("/v3/tables/{identity}/binding/apply", {
          params: { path: { identity: table.id } },
          body: {
            effective_on: preview!.data.effective_on,
            fingerprint: preview!.data.fingerprint,
            request_key: preview!.key,
            codes: selected,
            note: note.trim(),
          },
        }),
      ),
    (data) => {
      setApplied(data.applied);
      setConfirm(false);
      setPreview(null);
    },
  );
  const reset = () => {
    setPreview(null);
    setSelected([]);
    check.reset();
    apply.reset();
    setApplied(null);
  };
  return (
    <div className="stack">
      <fieldset
        className="p6-mapping"
        disabled={bind.isPending || check.isPending || apply.isPending}
      >
        <legend>{f.mapping}</legend>
        {roles.map((role) => (
          <Select
            key={role}
            label={f.roles[role]}
            value={mapping[role]}
            options={table.columns
              .filter(
                (c) =>
                  c.type ===
                  (role === "confirmed"
                    ? "checkbox"
                    : role === "sku"
                      ? "text"
                      : "money"),
              )
              .map((c) => ({ value: c.key, label: c.title }))}
            onChange={(key) => {
              setMapping({ ...mapping, [role]: key });
              reset();
            }}
          />
        ))}
        <Button
          disabled={!writable || !mappingValid || bound}
          onClick={() => bind.mutate(undefined)}
        >
          {f.bind}
        </Button>
        <PeriodPicker
          mode="date"
          label={f.effective}
          required
          max={new Date().toISOString().slice(0, 10)}
          value={effective}
          onChange={(value) => {
            setEffective(value);
            reset();
          }}
        />
        <Button
          disabled={!writable || !bound || !effective}
          onClick={() => check.mutate(undefined)}
        >
          {f.previewCosts}
        </Button>
      </fieldset>
      <Failure error={bind.error} />
      <Failure error={check.error} />
      {preview && (
        <>
          <p className="small muted">
            {f.effective}: {date(preview.data.effective_on)} · {f.eligible}:{" "}
            {preview.data.items.length} · {f.skipped}:{" "}
            {preview.data.skipped.length}
          </p>
          <Table tableId="finance.costs.2"
            caption={f.proposals}
            headings={[
              f.selected,
              f.code,
              f.name,
              f.currentCost,
              f.resultingCost,
              f.status,
            ]}
          >
            {(preview.data.proposals?.length
              ? preview.data.proposals
              : preview.data.items
            ).map((r: Data, i: number) => {
              const code = text(r.code);
              const eligible =
                eligibleCodes(preview.data.items).includes(code) &&
                r.confirmed !== false;
              return (
                <tr key={`${code}:${i}`}>
                  <td>
                    {eligible && (
                      <Checkbox
                        label={`${f.selected}: ${code}`}
                        checked={selected.includes(code)}
                        onChange={(checked) => {
                          setSelected(
                            checked
                              ? [...selected, code]
                              : selected.filter((v) => v !== code),
                          );
                          apply.reset();
                        }}
                      />
                    )}
                  </td>
                  <th scope="row">{code}</th>
                  <td>{text(r.sku_name, text(r.name))}</td>
                  <td>
                    <Value value={r.current} />
                  </td>
                  <td>
                    <Value value={r.cost} />
                  </td>
                  <td>
                    <Badge tone={eligible ? "info" : "warning"}>
                      {r.confirmed === false
                        ? f.needsReview
                        : f.stateNames[
                            text(r.state) as keyof typeof f.stateNames
                          ] || f.needsReview}
                    </Badge>
                  </td>
                </tr>
              );
            })}
          </Table>
          {preview.data.skipped.length > 0 && (
            <details>
              <summary>
                {f.skipped}: {preview.data.skipped.length}
              </summary>
              <ul>
                {preview.data.skipped.map((r: Data, i: number) => (
                  <li key={i}>{text(r.reason)}</li>
                ))}
              </ul>
            </details>
          )}
          <Button
            variant="primary"
            disabled={!writable || !selected.length || apply.isPending}
            onClick={() => setConfirm(true)}
          >
            {f.applyCosts} · {selected.length}
          </Button>
        </>
      )}
      {applied !== null && <p role="status">{f.applyResult(applied)}</p>}
      {!writable && <p className="small muted">{f.readonly}</p>}
      <Dialog
        open={confirm}
        onOpenChange={setConfirm}
        title={f.confirmApply}
        description={f.applyDescription}
      >
        <p>
          {f.effective}: {preview && date(preview.data.effective_on)} ·{" "}
          {f.selected}: {selected.length}
        </p>
        <Input
          label={f.comment}
          required
          minLength={3}
          maxLength={1000}
          value={note}
          onChange={(e) => setNote(e.target.value)}
        />
        <Failure error={apply.error} />
        <Button
          variant="primary"
          disabled={
            apply.isPending ||
            !preview ||
            !selected.length ||
            note.trim().length < 3
          }
          onClick={() => apply.mutate(undefined)}
        >
          {f.confirmApply}
        </Button>
      </Dialog>
    </div>
  );
}
