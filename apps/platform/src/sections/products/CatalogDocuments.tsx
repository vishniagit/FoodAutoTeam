import { blockTitle, layoutCopy } from "../../experience/layout-copy";
import { ScreenLayout, ScreenBlock } from "../../experience/ScreenLayout";
import { FormSection } from "../../ui/primitives";
import { TableRows } from "../../ui/TableRows";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { toast } from "sonner";
import { api } from "../../api/client";
import type { Me } from "../../shell/model";
import {
  Button,
  Card,
  Checkbox,
  Input,
  Select,
  Toolbar,
} from "../../ui/primitives";
import { Dialog } from "../../ui/overlays";
import PeriodPicker from "../../ui/PeriodPicker";
import { QueryState } from "../../shell/Screens";
import { date } from "../../lib/format";
import { c } from "./catalog-copy";
import { safeLink } from "../new-products/model";
import { catalogResult, readFile, type Document } from "./catalog-model";
import { ChoicePicker, useCatalogMutation } from "./catalog-shared";
import "./catalog.css";
export function CatalogDocuments({ me, sku }: { me: Me; sku?: string }) {
  const [expiring, setExpiring] = useState(false);
  const [offset, setOffset] = useState(0);
  const [edit, setEdit] = useState<Document | "new" | null>(null);
  const [history, setHistory] = useState<Document | null>(null);
  const query = useQuery({
    queryKey: [
      "platform",
      "products",
      "catalog",
      "documents",
      me.id,
      sku,
      expiring,
      offset,
    ],
    enabled: me.permissions.includes("compliance.read"),
    queryFn: () =>
      catalogResult(
        api.GET("/v3/products/catalog/documents", {
          params: { query: { sku, expiring, offset } },
        }),
      ),
  });
  if (!me.permissions.includes("compliance.read")) return null;
  return (
    <ScreenLayout page="products:documents" className="stack p15-catalog">
      <Toolbar>
        <label className="inline">
          <Checkbox
            label={c.expiring}
            checked={expiring}
            onChange={(v) => {
              setExpiring(v);
              setOffset(0);
            }}
          />
          <span>{c.expiring}</span>
        </label>
        {me.permissions.includes("compliance.write") && (
          <Button onClick={() => setEdit("new")}>{c.addDocument}</Button>
        )}
      </Toolbar>
      <QueryState
        pending={query.isPending}
        error={query.error}
        retry={() => void query.refetch()}
      />
      <ScreenBlock
        id="details"
        title={blockTitle(c.documents, layoutCopy.details)}
      >
        <Card title={c.documents}>
        <div className="table-scroll" tabIndex={0}>
          <TableRows tableId="products.documents" caption={c.documents}
              headings={
                <>
                  <tr>
                <th>{c.target}</th>
                <th>{c.kind}</th>
                <th>{c.number}</th>
                <th>{c.issued}</th>
                <th>{c.expires}</th>
                <th>{c.mode}</th>
              </tr>
                </>
              }
            >
              {query.data?.items.map((r) => (
                <tr key={r.id}>
                  <td>{r.sku_name}</td>
                  <td>
                    {c.kinds.find((k) => k.value === r.kind)?.label ?? r.kind}
                  </td>
                  <td>{r.number}</td>
                  <td>{date(r.valid_from)}</td>
                  <td>
                    {date(r.valid_until)}
                    {r.days_remaining < 0 && <div>{c.expired}</div>}
                  </td>
                  <td>
                    <div className="inline">
                      <Button asChild variant="ghost">
                        <a
                          href={
                            /^\/api\/attachments\/[a-zA-Z0-9-]+\/download$/.test(
                              r.file_ref,
                            )
                              ? r.file_ref
                              : safeLink(r.file_ref)
                          }
                          target="_blank"
                          rel="noreferrer"
                        >
                          {c.open}
                        </a>
                      </Button>
                      {me.permissions.includes("compliance.write") && (
                        <Button onClick={() => setEdit(r)}>{c.edit}</Button>
                      )}
                      <Button onClick={() => setHistory(r)}>
                        {c.documentHistory}
                      </Button>
                    </div>
                  </td>
                </tr>
              ))}
            </TableRows>
        </div>
        {query.data?.items.length === 0 && <p>{c.noDocuments}</p>}
      </Card>
      </ScreenBlock>
      <div className="inline">
        {offset > 0 && (
          <Button onClick={() => setOffset(offset - 100)}>{c.previous}</Button>
        )}
        {query.data?.has_more && (
          <Button onClick={() => setOffset(offset + 100)}>{c.next}</Button>
        )}
      </div>
      {me.permissions.includes("automation.write") && <ReminderSettings />}
      <Dialog
        open={!!edit}
        onOpenChange={(v) => {
          if (!v) setEdit(null);
        }}
        title={edit === "new" ? c.addDocument : c.editDocument}
        description={c.documents}
      >
        {edit && (
          <DocumentForm
            key={edit === "new" ? "new" : edit.revision}
            document={edit === "new" ? undefined : edit}
            sku={sku}
            done={() => setEdit(null)}
          />
        )}
      </Dialog>
      <Dialog
        open={!!history}
        onOpenChange={(v) => {
          if (!v) setHistory(null);
        }}
        title={c.documentHistory}
        description={history?.number ?? c.documents}
      >
        {history && <DocumentHistory id={history.id} />}
      </Dialog>
    </ScreenLayout>
  );
}
function DocumentHistory({ id }: { id: string }) {
  const query = useQuery({
    queryKey: ["platform", "products", "catalog", "document-history", id],
    queryFn: () =>
      catalogResult(
        api.GET("/v3/products/catalog/documents/{identity}/history", {
          params: { path: { identity: id } },
        }),
      ),
  });
  return (
    <>
      <QueryState
        pending={query.isPending}
        error={query.error}
        retry={() => void query.refetch()}
      />
      {query.data?.items.map((entry, index) => (
        <p key={index}>
          {date(entry.at)} · {entry.after.number} ·{" "}
          {date(entry.after.valid_from)} — {date(entry.after.valid_until)}
          {entry.before && (
            <small>
              {" "}
              · {c.beforeAfter}: {entry.before.number} → {entry.after.number}
            </small>
          )}
        </p>
      ))}
    </>
  );
}
function DocumentForm({
  document,
  sku,
  done,
}: {
  document?: Document;
  sku?: string;
  done: () => void;
}) {
  const [target, setTarget] = useState(document?.sku_id ?? sku ?? "");
  const [kind, setKind] = useState(document?.kind ?? "declaration");
  const [from, setFrom] = useState(
    document?.valid_from ?? new Date().toISOString().slice(0, 10),
  );
  const [until, setUntil] = useState(document?.valid_until ?? "");
  const [file, setFile] = useState<File | null>(null);
  const [request] = useState(crypto.randomUUID());
  const save = useCatalogMutation(async (form: FormData) => {
    const body = {
      sku_id: target,
      kind,
      number: String(form.get("number")),
      valid_from: from,
      valid_until: until,
      file_ref: String(form.get("url")),
      revision: document?.revision,
      request_id: request,
      file: file
        ? {
            file_name: file.name,
            mime_type: file.type,
            content_base64: await readFile(file, 20 * 1024 * 1024),
          }
        : null,
    };
    return document
      ? catalogResult(
          api.PUT("/v3/products/catalog/documents/{identity}", {
            params: { path: { identity: document.id } },
            body,
          }),
        )
      : catalogResult(api.POST("/v3/products/catalog/documents", { body }));
  }, done);
  return (
    <form
      className="stack"
      onSubmit={(e) => {
        e.preventDefault();
        save.mutate(new FormData(e.currentTarget));
      }}
    >
      <FormSection>
        {!document && !sku && (
          <ChoicePicker value={target} onChange={setTarget} />
        )}
        <Select
          label={c.kind}
          value={kind}
          onChange={setKind}
          options={[...c.kinds]}
        />
        <Input
          label={c.number}
          name="number"
          defaultValue={document?.number}
          required
          minLength={2}
          maxLength={120}
        />
        <div className="p15-fields">
          <PeriodPicker
            label={c.issued}
            mode="date"
            value={from}
            onChange={setFrom}
            required
          />
          <PeriodPicker
            label={c.expires}
            mode="date"
            value={until}
            onChange={setUntil}
            min={from}
            required
          />
        </div>
        <Input
          label={c.file}
          type="file"
          accept="application/pdf,image/png,image/jpeg"
          onChange={(e) => setFile(e.target.files?.[0] ?? null)}
        />
        <Input
          label={c.fileUrl}
          name="url"
          defaultValue={document?.file_ref ?? ""}
          required={!file}
        />
        {save.error && <p role="alert">{save.error.message}</p>}
        <Button
          type="submit"
          disabled={
            !target || !from || !until || until < from || save.isPending
          }
        >
          {c.save}
        </Button>
      </FormSection>
    </form>
  );
}
function ReminderSettings() {
  const query = useQuery({
    queryKey: ["platform", "products", "catalog", "expiry"],
    queryFn: () => catalogResult(api.GET("/v3/products/catalog/expiry")),
  });
  const scan = useCatalogMutation(
    () =>
      catalogResult(
        api.POST("/v3/products/catalog/expiry/scan", {
          body: { policy_version: query.data!.policy.version },
        }),
      ),
    () => toast.success(c.checked),
  );
  const [editing, setEditing] = useState(false);
  return (
    <Card title={c.reminders}>
      <p>{query.data?.policy.enabled ? c.enabled : c.no}</p>
      <div className="inline">
        <Button
          disabled={!query.data || scan.isPending}
          onClick={() => scan.mutate()}
        >
          {c.scan}
        </Button>
        <Button disabled={!query.data} onClick={() => setEditing(true)}>
          {c.configure}
        </Button>
      </div>
      {scan.error && <p role="alert">{scan.error.message}</p>}
      <Dialog
        open={editing}
        onOpenChange={setEditing}
        title={c.configure}
        description={c.reminders}
      >
        {query.data && (
          <PolicyForm
            policy={query.data.policy}
            done={() => setEditing(false)}
          />
        )}
      </Dialog>
    </Card>
  );
}
function PolicyForm({
  policy,
  done,
}: {
  policy: { version: number; enabled: boolean; routes: Record<string, string> };
  done: () => void;
}) {
  const [enabled, setEnabled] = useState(policy.enabled);
  const [routes, setRoutes] = useState(policy.routes);
  const save = useCatalogMutation(
    () =>
      catalogResult(
        api.PUT("/v3/products/catalog/expiry/policy", {
          body: {
            version: policy.version,
            enabled,
            routes: routes as Record<"60" | "30" | "7" | "0", "head">,
          },
        }),
      ),
    done,
  );
  return (
    <form
      className="stack"
      onSubmit={(e) => {
        e.preventDefault();
        save.mutate();
      }}
    >
      <FormSection>
        <label className="inline">
          <Checkbox label={c.enabled} checked={enabled} onChange={setEnabled} />
          <span>{c.enabled}</span>
        </label>
        {["60", "30", "7", "0"].map((day) => (
          <Select
            key={day}
            label={c.threshold(day)}
            value={routes[day]}
            onChange={(v) => setRoutes({ ...routes, [day]: v })}
            options={[...c.policyRoles]}
          />
        ))}
        {save.error && <p role="alert">{save.error.message}</p>}
        <Button type="submit" disabled={save.isPending}>
          {c.save}
        </Button>
      </FormSection>
    </form>
  );
}
