import { FieldHelp } from "../../help/FieldHelp";
import { p12 } from "../../i18n/p12";
import { supplyUx as ux } from "./ux-copy";
import { effectiveRoles } from "../../shell/model";
import { blockTitle, layoutCopy } from "../../experience/layout-copy";
import { ScreenLayout, ScreenBlock } from "../../experience/ScreenLayout";
import { CustomFields } from "../../ui/CustomFields";
import { TableRows } from "../../ui/TableRows";
import { useScreenParams } from "../../experience/Navigation";
import { procurementStatus, procurementText } from "../../i18n/procurement";
import { p20 } from "../../i18n/p20";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { result, type Me } from "../../shell/model";
import { Badge, Button, Card, EmptyState, Select, Toolbar } from "../../ui/primitives";
import { SidePanel } from "../../ui/SidePanel";
import { Dialog } from "../../ui/overlays";
import {
  DateValue,
  State,
  Value,
  record,
  rows,
  text,
  type Row,
} from "../../ui/Operations";
import { Fields, ProcurementForm, type Field } from "./ProcurementForm";
import { number, today, type Draft } from "./procurement-model";
import { supplyKey } from "./queries";
import SupplierQuotePanel from "./ProcurementQuotes";
import { ContextTableRow } from "../../ui/ContextTableRow";
import { objectActions } from "../../ui/ContextMenu";
import { requestObjectTask } from "../../ui/InteractionHost";
import { p24 } from "../../i18n/p24";
type SupplierUser = Pick<Me, "roles" | "permissions" | "available_roles">;
const profileLabels = {
  country: p20.copy104,
  legal_name: p20.copy105,
  legal_id: p20.copy106,
  website: p20.copy107,
  contacts: p20.copy108,
  factories: p20.copy109,
  capabilities: p20.copy110,
  terms: p20.copy111,
  source_note: p20.copy112,
};
const statusLabels: Record<string, string> = {
  found: p20.copy113,
  rfq: p20.copy114,
  quoted: p20.copy115,
  samples: p20.copy116,
  evaluation: p20.copy117,
  contract: p20.copy118,
  active: p20.copy119,
  blocked: p20.copy120,
};
const transitions: Record<string, string[]> = {
  found: ["rfq", "blocked"],
  rfq: ["quoted", "blocked"],
  quoted: ["samples", "blocked"],
  samples: ["evaluation", "blocked"],
  evaluation: ["contract", "blocked"],
  contract: ["active", "blocked"],
  active: ["blocked"],
  blocked: ["found"],
};
export function ProcurementSuppliers({
  me,
  search,
}: {
  me: SupplierUser;
  search: string;
}) {
  const query = useQuery({
    queryKey: [...supplyKey, "procurement", "suppliers"],
    queryFn: ({ signal }) =>
      result(api.GET("/v3/supply/procurement/suppliers", { signal })).then(
        record,
      ),
  });
  const params = useScreenParams();
  const [focus, setFocus] = useState<string | null>(() =>
      params.get("tab") === "suppliers" ? params.get("selected") : null,
    ),
    [create, setCreate] = useState(false),
    [status, setStatus] = useState("all");
  const data = query.data ?? {},
    items = rows(data.items).filter((r) =>
      (status === "all" || r.status === status) && [r.name, r.country]
        .join(" ")
        .toLocaleLowerCase("ru")
        .includes(search.toLocaleLowerCase("ru")),
    );
  return (
    <ScreenLayout
      page="supply:suppliers"
      className="stack dashboard-gap"
      data-p20-tab="suppliers"
    >
      <State query={query} />
      {query.data && (
        <>
          <Toolbar>
            <Select label={p20.copy039} value={status} onChange={setStatus}
              options={[{ value: "all", label: p20.copy034 }, ...Object.entries(statusLabels).map(([value, label]) => ({ value, label }))]} />
            {data.can_write === true && (
              <Button variant="primary" onClick={() => setCreate(true)}>
                {p20.copy121}
              </Button>
            )}
            <Button onClick={() => void query.refetch()}>{p20.copy036}</Button>
          </Toolbar>
          {
            <ScreenBlock
              id="details"
              title={blockTitle(p20.copy122, layoutCopy.details)}
            >
              <Card title={p20.copy122}>
              <p className="muted">{ux.defaultSupplierTerms}</p>
              <div className="p20-table">
                <TableRows
                    emptyState={
                      <EmptyState
                        title={p20.copy125}
              reason={search || status !== "all" ? p20.copy126 : p20.copy127}
                      />
                    }
                    tableId="supply.procurement.suppliers" caption={p20.copy122}
                    headings={
                      <>
                        <tr>
                      {[
                        p20.copy014,
                        p20.copy039,
                        p20.copy028,
                        ux.defaultMinimum,
                        ux.defaultMultiple,
                        p12.quality,
                        p24.actions,
                      ].map((s) => (
                        <th key={s} scope="col">
                          {s}
                        </th>
                      ))}
                    </tr>
                      </>
                    }
                  >
                    {items.map((r) => (
                      <ContextTableRow
                        key={text(r.id)}
                        label={text(r.name)}
                        actions={objectActions({
                          open: () => setFocus(text(r.id)),
                          preview: () => setFocus(text(r.id)),
                          edit:
                            data.can_write === true
                              ? () => setFocus(text(r.id))
                              : undefined,
                          href: `/supply?tab=suppliers&selected=${encodeURIComponent(text(r.id))}`,
                          code: text(r.id),
                          task: me.permissions.includes("tasks.write")
                            ? () =>
                                requestObjectTask({
                                  title: text(r.name),
                                  href: `/supply?tab=suppliers&selected=${encodeURIComponent(text(r.id))}`,
                                })
                            : undefined,
                        })}
                      >
                        <td>
                          <button
                            className="p12-product"
                            onClick={() => setFocus(text(r.id))}
                          >
                            <strong>{text(r.name)}</strong>
                            <small>{text(r.country)}</small>
                          </button>
                        </td>
                        <td>
                          {statusLabels[text(r.status)] ?? text(r.status)}
                        </td>
                        <td>
                          <Value value={r.lead_days} />
                        </td>
                        <td>
                          <Value value={r.moq} />
                        </td>
                        <td>
                          <Value value={r.pack_size} />
                        </td>
                        <td>
                          {r.quality_rating == null ? ux.noReceipts : (
                            <FieldHelp title={p12.quality} text={p12.qualityHint} inline={<Value value={r.quality_rating} />} />
                          )}
                        </td>
                      </ContextTableRow>
                    ))}
                  </TableRows>
              </div>
              </Card>
            </ScreenBlock>
          }
        </>
      )}
      <Dialog
        open={create}
        onOpenChange={setCreate}
        title={p20.copy121}
        description={p20.copy128}
      >
        <SupplierForm done={() => setCreate(false)} />
      </Dialog>
      <SidePanel
        open={!!focus}
        close={() => setFocus(null)}
        title={p20.copy129}
        description={p20.copy130}
      >
        {focus && <SupplierDetail identity={focus} me={me} />}
      </SidePanel>
    </ScreenLayout>
  );
}
function SupplierForm({
  supplier = {},
  done,
}: {
  supplier?: Row;
  done: () => void;
}) {
  const fields: Field[] = [
    { key: "name", label: p20.copy131 },
    { key: "country", label: p20.copy104 },
    { key: "language", label: p20.copy132 },
    { key: "lead_days", label: p20.copy028, type: "number", min: 1, max: 365 },
    { key: "moq", label: p20.copy133, type: "number", min: 1 },
    { key: "pack_size", label: p20.copy134, type: "number", min: 1 },
  ];
  return (
    <>
      <ProcurementForm
        fields={fields}
        initial={{
          name: text(supplier.name, ""),
          country: text(supplier.country, ""),
          language: text(supplier.language, p20.copy135),
          lead_days: text(supplier.lead_days, "14"),
          moq: text(supplier.moq, "1"),
          pack_size: text(supplier.pack_size, "1"),
        }}
        submit={(v) => {
          const body = {
            name: v.name,
            country: v.country,
            language: v.language,
            lead_days: Number(v.lead_days),
            moq: Number(v.moq),
            pack_size: Number(v.pack_size),
          };
          return supplier.id
            ? result(
                api.PUT("/v3/supply/procurement/suppliers/{identity}", {
                  params: { path: { identity: text(supplier.id) } },
                  body: { ...body, version: number(supplier.version) },
                }),
              )
            : result(api.POST("/v3/supply/procurement/suppliers", { body }));
        }}
        done={done}
      />
    </>
  );
}
function SupplierDetail({
  identity,
  me,
}: {
  identity: string;
  me: SupplierUser;
}) {
  const query = useQuery({
    queryKey: [...supplyKey, "procurement", "supplier", identity],
    queryFn: ({ signal }) =>
      result(
        api.GET("/v3/supply/procurement/suppliers/{identity}", {
          params: { path: { identity: identity } },
          signal,
        }),
      ).then(record),
  });
  const [edit, setEdit] = useState(false),
    [contract, setContract] = useState<Row | null>(null),
    [status, setStatus] = useState<string | null>(null);
  const data = query.data ?? {},
    canWrite = me.permissions.includes("suppliers.write");
  return (
    <div className="stack p20-detail">
      <State query={query} />
      {query.data && (
        <>
          <div className="row-between p12-wrap">
            <h3>{text(data.name)}</h3>
            <Badge>{statusLabels[text(data.status)]}</Badge>
            {canWrite && (
              <Button onClick={() => setEdit(!edit)}>
                {edit ? p20.copy136 : p20.copy137}
              </Button>
            )}
          </div>
          {edit ? (
            <SupplierForm supplier={data} done={() => setEdit(false)} />
          ) : (
            <dl className="p20-facts">
              <dt>{p20.copy104}</dt>
              <dd>{text(data.country)}</dd>
              <dt>{p20.copy138}</dt>
              <dd>{text(data.language)}</dd>
              <dt>{p20.copy028}</dt>
              <dd>
                <Value value={data.lead_days} />
              </dd>
              <dt>{p20.copy029}</dt>
              <dd>
                <Value value={data.moq} />
              </dd>
              <dt>{p20.copy030}</dt>
              <dd>
                <Value value={data.pack_size} />
              </dd>
              {Object.entries(profileLabels).map(([key, label]) => (
                <div key={key}>
                  <dt>{label}</dt>
                  <dd>
                    {text(
                      record(record(data.profile).details)[key],
                      p20.copy139,
                    )}
                  </dd>
                </div>
              ))}
            </dl>
          )}
          <CustomFields entity="supplier" objectId={identity}
            canWrite={canWrite}
          />
          {canWrite && <ProfileForm supplier={data} />}
          {canWrite && (
            <div className="p20-actions">
              {(transitions[text(data.status)] ?? []).map((next) => (
                <Button key={next} onClick={() => setStatus(next)}>
                  {statusLabels[next]}
                </Button>
              ))}
            </div>
          )}
          {status && (
            <ProcurementForm
              key={status}
              fields={[]}
              initial={{}}
              submit={() =>
                result(
                  api.PATCH(
                    "/v3/supply/procurement/suppliers/{identity}/status",
                    {
                      params: { path: { identity: identity } },
                      body: {
                        version: number(data.version),
                        status: status as
                          | "found"
                          | "rfq"
                          | "quoted"
                          | "samples"
                          | "evaluation"
                          | "contract"
                          | "active"
                          | "blocked",
                      },
                    },
                  ),
                )
              }
              done={() => setStatus(null)}
              label={procurementText.confirmStatus(statusLabels[status])}
            />
          )}
          <div className="row-between">
            <h3>{p20.copy140}</h3>
            {canWrite && (
              <Button onClick={() => setContract({})}>{p20.copy141}</Button>
            )}
          </div>
          {rows(data.contracts).map((r) => (
            <ContractCard
              key={text(r.id)}
              contract={r}
              supplier={data}
              me={me}
              edit={() => setContract(r)}
            />
          ))}
          {!rows(data.contracts).length && (
            <p className="muted">{p20.copy142}</p>
          )}
          {contract && (
            <ContractForm
              contract={contract}
              supplier={data}
              done={() => setContract(null)}
            />
          )}
          <SupplierQuotePanel supplier={data} canWrite={canWrite} />
          <h3>{p20.copy143}</h3>
          {rows(data.orders).map((r) => (
            <p key={text(r.id)}>
              {text(r.sku_name)} · <Value value={r.quantity} /> {p20.copy020}
              <DateValue value={r.expected_on} /> ·{" "}
              {r.stage ? text(r.stage) : procurementStatus(r.status)}
            </p>
          ))}
          {!rows(data.orders).length && (
            <p className="muted">
              {data.orders_available === false
                ? text(data.orders_reason)
                : p20.copy144}
            </p>
          )}
        </>
      )}
    </div>
  );
}
const termLabels = {
  payment: p20.copy145,
  quality: p20.copy123,
  liability: p20.copy146,
  delivery: p20.copy147,
};
function ProfileForm({ supplier }: { supplier: Row }) {
  const [edit, setEdit] = useState(false);
  const profile = record(supplier.profile),
    data = record(profile.details);
  return (
    <>
      <Button onClick={() => setEdit(!edit)}>
        {edit ? p20.copy148 : p20.copy149}
      </Button>
      {edit && (
        <ProcurementForm
          initial={{
            role: text(data.role, "manufacturer"),
            ...Object.fromEntries(
              Object.keys(profileLabels).map((key) => [
                key,
                text(
                  data[key],
                  key === "country" ? text(supplier.country, "") : "",
                ),
              ]),
            ),
          }}
          fields={[
            {
              key: "role",
              label: p20.copy150,
              options: [
                { value: "manufacturer", label: p20.copy151 },
                { value: "trader", label: p20.copy152 },
                { value: "both", label: p20.copy153 },
              ],
            },
            ...Object.entries(profileLabels).map(([key, label]): Field => ({
              key,
              label,
              type: [
                "contacts",
                "capabilities",
                "factories",
                "terms",
                "source_note",
              ].includes(key)
                ? "textarea"
                : undefined,
              required: ["country", "source_note"].includes(key),
            })),
          ]}
          submit={(v) =>
            result(
              api.PUT("/v3/supply/procurement/suppliers/{identity}/profile", {
                params: { path: { identity: text(supplier.id) } },
                body: {
                  version: number(profile.version),
                  role: v.role as "manufacturer" | "trader" | "both",
                  country: v.country,
                  legal_name: v.legal_name,
                  legal_id: v.legal_id,
                  website: v.website,
                  contacts: v.contacts,
                  capabilities: v.capabilities,
                  factories: v.factories,
                  terms: v.terms,
                  source_note: v.source_note,
                },
              }),
            )
          }
          done={() => setEdit(false)}
        />
      )}
    </>
  );
}
function ContractForm({
  contract,
  supplier,
  done,
}: {
  contract: Row;
  supplier: Row;
  done: () => void;
}) {
  const terms = record(contract.terms);
  const [deviations, setDeviations] = useState<Draft[]>(() =>
    rows(contract.deviations).map((r) => ({
      clause: text(r.clause, "payment"),
      source_quote: text(r.source_quote, ""),
      comment: text(r.comment, ""),
      severe: String(r.severe === true),
    })),
  );
  return (
    <Card title={contract.id ? p20.copy154 : p20.copy155}>
      <ProcurementForm
        fields={[
          { key: "reference", label: p20.copy156 },
          { key: "title", label: p20.copy157 },
          {
            key: "source_text",
            label: p20.copy158,
            type: "textarea",
            required: true,
            maxLength: 100000,
          },
          ...Object.entries(termLabels).map(([key, label]): Field => ({
            key,
            label,
            type: "textarea",
            required: true,
          })),
        ]}
        initial={{
          reference: text(contract.reference, ""),
          title: text(contract.title, ""),
          source_text: text(contract.source_text, ""),
          ...Object.fromEntries(
            Object.keys(termLabels).map((key) => [key, text(terms[key], "")]),
          ),
        }}
        submit={(v) => {
          const body = {
            supplier_id: text(supplier.id),
            reference: v.reference,
            title: v.title,
            source_text: v.source_text,
            terms: {
              payment: v.payment,
              quality: v.quality,
              liability: v.liability,
              delivery: v.delivery,
            },
            deviations: deviations.map((r) => ({
              clause: text(r.clause) as
                "payment" | "quality" | "liability" | "delivery",
              source_quote: text(r.source_quote),
              comment: text(r.comment),
              severe: r.severe === "true",
            })),
          };
          return contract.id
            ? result(
                api.PUT("/v3/supply/procurement/contracts/{identity}", {
                  params: { path: { identity: text(contract.id) } },
                  body: { ...body, version: number(contract.version) },
                }),
              )
            : result(api.POST("/v3/supply/procurement/contracts", { body }));
        }}
        validate={(v) =>
          deviations.some(
            (r) =>
              r.source_quote.trim().length < 3 ||
              r.comment.trim().length < 3 ||
              !v.source_text.includes(r.source_quote),
          )
            ? p20.copy203
            : ""
        }
        done={done}
      >
        <div className="stack p20-form p20-span">
          <div className="row-between">
            <h3>{p20.copy204}</h3>
            <Button
              type="button"
              disabled={deviations.length >= 50}
              onClick={() =>
                setDeviations((old) => [
                  ...old,
                  {
                    clause: "payment",
                    source_quote: "",
                    comment: "",
                    severe: "false",
                  },
                ])
              }
            >
              {p20.copy205}
            </Button>
          </div>
          {deviations.map((row, index) => (
            <Card key={index} title={procurementText.deviationTitle(index + 1)}>
              <Fields
                value={row}
                fields={[
                  {
                    key: "clause",
                    label: p20.copy206,
                    options: Object.entries(termLabels).map(
                      ([value, label]) => ({ value, label }),
                    ),
                  },
                  {
                    key: "source_quote",
                    label: p20.copy207,
                    type: "textarea",
                    required: true,
                    maxLength: 2000,
                  },
                  {
                    key: "comment",
                    label: p20.copy208,
                    type: "textarea",
                    required: true,
                    maxLength: 2000,
                  },
                  { key: "severe", label: p20.copy209, type: "checkbox" },
                ]}
                set={(next) =>
                  setDeviations((old) =>
                    old.map((r, i) => (i === index ? next : r)),
                  )
                }
              />
              <Button
                type="button"
                onClick={() =>
                  setDeviations((old) => old.filter((_, i) => i !== index))
                }
              >
                {p20.copy210}
              </Button>
            </Card>
          ))}
        </div>
      </ProcurementForm>
    </Card>
  );
}
function ContractCard({
  contract: r,
  supplier,
  me,
  edit,
}: {
  contract: Row;
  supplier: Row;
  me: SupplierUser;
  edit: () => void;
}) {
  const [action, setAction] = useState("");
  const labels: Record<string, string> = {
    submit: p20.copy159,
    approve: p20.copy003,
    reject: p20.copy084,
    sign: p20.copy160,
  };
  const manager = effectiveRoles(me).some((role) => ["head", "admin"].includes(role));
  const actions = ["draft", "rejected"].includes(text(r.status))
    ? ["submit"]
    : manager && r.status === "review"
      ? ["approve", "reject"]
      : manager && r.status === "approved"
        ? ["sign"]
        : [];
  return (
    <Card title={text(r.title)}>
      <p>
        {text(r.reference)} · {procurementStatus(r.status)}
      </p>
      <dl className="p20-facts">
        {Object.entries(termLabels).map(([key, label]) => (
          <div key={key}>
            <dt>{label}</dt>
            <dd>{text(record(r.terms)[key])}</dd>
          </div>
        ))}
      </dl>
      <details>
        <summary>{p20.copy161}</summary>
        <p className="p20-prose">{text(r.source_text)}</p>
        {rows(r.history).map((h, i) => (
          <p key={i}>
            {procurementStatus(h.action)} · <DateValue value={h.at} /> ·{" "}
            {text(h.reason, "")}
          </p>
        ))}
      </details>
      {me.permissions.includes("suppliers.write") && (
        <div className="p20-actions">
          {r.status !== "signed" && (
            <Button onClick={edit}>{p20.copy154}</Button>
          )}
          {actions.map((key) => (
            <Button key={key} onClick={() => setAction(key)}>
              {labels[key]}
            </Button>
          ))}
        </div>
      )}
      {action && (
        <ProcurementForm
          key={action}
          initial={{
            reason: "",
            signed_reference: "",
            signed_on: today(),
            activate_supplier: "false",
          }}
          fields={[
            {
              key: "reason",
              label: p20.copy162,
              type: "textarea",
              required: action === "reject",
            },
            ...(action === "sign"
              ? [
                  { key: "signed_reference", label: p20.copy163 },
                  {
                    key: "signed_on",
                    label: p20.copy164,
                    type: "date" as const,
                  },
                  {
                    key: "activate_supplier",
                    label: p20.copy165,
                    type: "checkbox" as const,
                  },
                ]
              : []),
          ]}
          submit={(v) =>
            result(
              api.POST("/v3/supply/procurement/contracts/{identity}/decision", {
                params: { path: { identity: text(r.id) } },
                body: {
                  version: number(r.version),
                  action: action as "submit" | "approve" | "reject" | "sign",
                  reason: v.reason,
                  signed_reference: v.signed_reference,
                  signed_on: action === "sign" ? v.signed_on : undefined,
                  activate_supplier:
                    action === "sign" && v.activate_supplier === "true",
                  supplier_version: number(supplier.version),
                },
              }),
            )
          }
          done={() => setAction("")}
          label={labels[action]}
        />
      )}
    </Card>
  );
}
