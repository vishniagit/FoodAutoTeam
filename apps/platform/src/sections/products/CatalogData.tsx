import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import type { Me } from "../../shell/model";
import { Button, Card, Checkbox, Input, Select } from "../../ui/primitives";
import PeriodPicker from "../../ui/PeriodPicker";
import { QueryState } from "../../shell/Screens";
import { Dialog } from "../../ui/overlays";
import { c } from "./catalog-copy";
import { p } from "./copy";
import {
  catalogResult,
  nullableNumber,
  type CatalogData as Data,
  type Spec,
} from "./catalog-model";
import { useCatalogMutation } from "./catalog-shared";
import "./catalog.css";
import { InlineEdit } from "../../ui/InlineEdit";
import { useObjectFileDrop } from "../../ui/DragDrop";
import { result } from "../../shell/model";
import { useQueryClient } from "@tanstack/react-query";

export function CatalogData({ id, me }: { id: string; me: Me }) {
  const files = useObjectFileDrop("product", id);
  const query = useQuery({
    queryKey: ["platform", "products", "catalog", "data", id, me.id],
    queryFn: () =>
      catalogResult(
        api.GET("/v3/products/catalog/items/{identity}/data", {
          params: { path: { identity: id } },
        }),
      ),
  });
  return (
    <div className="stack p15-catalog" {...files.handlers}>
      {files.state}
      <QueryState
        pending={query.isPending}
        error={query.error}
        retry={() => void query.refetch()}
      />
      <Button variant="ghost" onClick={() => void query.refetch()}>
        {c.reload}
      </Button>
      {query.data && <DataForms key={id} data={query.data} me={me} />}
    </div>
  );
}
function DataForms({ data, me }: { data: Data; me: Me }) {
  const client = useQueryClient();
  const core = data.core;
  const write =
    me.permissions.includes("catalog.write") && core.status !== "archived";
  const [bundle, setBundle] = useState(core.is_bundle);
  const [attr, setAttr] = useState<Data["attributes"][number] | null>(null);
  const edit = useCatalogMutation((form: FormData) =>
    catalogResult(
      api.PATCH("/v3/products/catalog/items/{identity}/data", {
        params: { path: { identity: core.id } },
        body: {
          version: core.version,
          name: String(form.get("name")),
          category: String(form.get("category")),
          brand: String(form.get("brand")),
          ean: String(form.get("ean")) || null,
          is_bundle: bundle,
        },
      }),
    ),
  );
  const status = useCatalogMutation(() =>
    catalogResult(
      api.POST("/v3/products/catalog/items/{identity}/status", {
        params: { path: { identity: core.id } },
        body: { version: core.version },
      }),
    ),
  );
  const [confirmStatus, setConfirmStatus] = useState(false);
  return (
    <>
      <Card title={c.base}>
        <dl className="live-facts">
          {(["name", "brand", "category", "ean"] as const).map((field) => (
            <div key={field}>
              <dt>
                {field === "name"
                  ? p.title
                  : field === "category"
                    ? p.category
                    : field === "brand"
                      ? p.brand
                      : "EAN-13"}
              </dt>
              <dd>
                <InlineEdit
                  label={
                    field === "name"
                      ? p.title
                      : field === "category"
                        ? p.category
                        : field === "brand"
                          ? p.brand
                          : "EAN-13"
                  }
                  value={core[field] ?? ""}
                  disabled={!write}
                  required={field === "name" || field === "category"}
                  refresh={() =>
                    client.invalidateQueries({
                      queryKey: ["platform", "products"],
                    })
                  }
                  save={async (value) => {
                    await result(
                      api.PATCH("/v3/products/catalog/items/{identity}/data", {
                        params: { path: { identity: core.id } },
                        body: {
                          version: core.version,
                          name: core.name,
                          category: core.category,
                          brand: core.brand,
                          is_bundle: core.is_bundle,
                          ean: core.ean,
                          [field]: field === "ean" ? value || null : value,
                        },
                      }),
                    );
                    await client.invalidateQueries({
                      queryKey: ["platform", "products"],
                    });
                  }}
                />
              </dd>
            </div>
          ))}
        </dl>
        <form
          className="stack"
          onSubmit={(e) => {
            e.preventDefault();
            edit.mutate(new FormData(e.currentTarget));
          }}
        >
          <div className="p15-fields">
            {[
              ["name", p.title, core.name],
              ["brand", p.brand, core.brand],
              ["category", p.category, core.category],
              ["ean", "EAN-13", core.ean || ""],
            ].map(([name, label, value]) => (
              <Input
                key={name}
                name={name}
                label={label}
                defaultValue={value}
                disabled={!write}
                required={["name", "category"].includes(name)}
              />
            ))}
          </div>
          <fieldset disabled={!write}>
            <label className="inline">
              <Checkbox
                label={c.bundle}
                checked={bundle}
                onChange={setBundle}
              />
              <span>{c.bundle}</span>
            </label>
          </fieldset>
          <p>
            {p.status}:{" "}
            {p.statuses[core.status as keyof typeof p.statuses] ?? core.status}
          </p>
          {edit.error && <p role="alert">{edit.error.message}</p>}
          <div className="inline">
            {write && (
              <Button type="submit" disabled={edit.isPending}>
                {c.save}
              </Button>
            )}
            {me.permissions.includes("catalog.write") && (
              <Button
                variant="secondary"
                onClick={() => setConfirmStatus(true)}
              >
                {core.status === "archived" ? c.restore : c.archive}
              </Button>
            )}
          </div>
        </form>
      </Card>
      <Dialog
        open={confirmStatus}
        onOpenChange={setConfirmStatus}
        title={c.confirmAction}
        description={core.name}
      >
        <Button
          disabled={status.isPending}
          onClick={() =>
            status.mutate(undefined, {
              onSuccess: () => setConfirmStatus(false),
            })
          }
        >
          {core.status === "archived" ? c.restore : c.archive}
        </Button>
        {status.error && <p role="alert">{status.error.message}</p>}
      </Dialog>
      <Card title={c.provenance}>
        <dl className="live-facts">
          {data.provenance.map((r) => (
            <div key={r.field_key}>
              <dt>{r.label}</dt>
              <dd>
                {r.source || c.sourceMissing}
                {r.reference && ` · ${r.reference}`}
                {r.current === false && <small> · {c.stale}</small>}
              </dd>
            </div>
          ))}
        </dl>
      </Card>
      <SpecForm id={core.id} value={data.spec} write={write} />
      <Card title={c.operations}>
        <div className="table-scroll" tabIndex={0}>
          <table>
            <thead>
              <tr>
                <th>{c.value}</th>
                <th>{c.source}</th>
                <th>{c.mode}</th>
              </tr>
            </thead>
            <tbody>
              {data.attributes.map((r) => (
                <tr key={r.key}>
                  <td>
                    <strong>{r.label}</strong>
                    <div>
                      {r.value == null
                        ? c.missing
                        : typeof r.value === "boolean"
                          ? r.value
                            ? c.yes
                            : c.no
                          : String(r.value)}
                    </div>
                  </td>
                  <td>
                    {r.source_ref || c.sourceMissing}
                    {r.source_current === false && <small> · {c.stale}</small>}
                  </td>
                  <td>
                    {r.may_write && core.status !== "archived" && (
                      <Button onClick={() => setAttr(r)}>{c.edit}</Button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
      <Dialog
        open={!!attr}
        onOpenChange={(v) => {
          if (!v) setAttr(null);
        }}
        title={attr?.label ?? c.operations}
        description={c.reference}
      >
        {attr && (
          <AttributeForm
            key={attr.key}
            attr={attr}
            core={core}
            done={() => setAttr(null)}
          />
        )}
      </Dialog>
    </>
  );
}
function SpecForm({
  id,
  value,
  write,
}: {
  id: string;
  value: Spec;
  write: boolean;
}) {
  const [confirmed, setConfirmed] = useState(value.facts_confirmed ?? false);
  const save = useCatalogMutation((form: FormData) => {
    const body: Spec = {
      version: value.version,
      facts_confirmed: confirmed,
      allergens:
        String(form.get("allergens")).trim().toLowerCase() === "нет"
          ? []
          : String(form.get("allergens")).trim()
            ? String(form.get("allergens"))
                .split(";")
                .map((v) => v.trim())
            : null,
    };
    for (const key of [
      "energy_kcal",
      "protein_g",
      "fat_g",
      "carbs_g",
      "net_weight_g",
      "shelf_life_days",
    ] as const)
      body[key] = nullableNumber(String(form.get(key)));
    for (const key of [
      "ingredients",
      "storage",
      "manufacturer_name",
      "manufacturer_address",
      "source_note",
    ] as const)
      body[key] = String(form.get(key)).trim() || null;
    return catalogResult(
      api.PUT("/v3/products/catalog/items/{identity}/spec", {
        params: { path: { identity: id } },
        body,
      }),
    );
  });
  return (
    <Card title={c.nutrition}>
      <form
        className="stack"
        onSubmit={(e) => {
          e.preventDefault();
          save.mutate(new FormData(e.currentTarget));
        }}
      >
        <div className="p15-fields">
          {Object.entries(c.fields).map(([key, label]) => {
            const numeric = [
              "energy_kcal",
              "protein_g",
              "fat_g",
              "carbs_g",
              "net_weight_g",
              "shelf_life_days",
            ].includes(key);
            return (
              <Input
                key={key}
                name={key}
                label={label}
                type={numeric ? "number" : "text"}
                min={0}
                step={key === "shelf_life_days" ? "1" : "0.01"}
                defaultValue={String(value[key as keyof Spec] ?? "")}
                disabled={!write}
              />
            );
          })}
          <Input
            name="allergens"
            label={c.allergens}
            defaultValue={
              value.allergens?.length === 0
                ? "нет"
                : (value.allergens?.join("; ") ?? "")
            }
            disabled={!write}
          />
        </div>
        <small className="muted">{c.allergensHint}</small>
        <fieldset disabled={!write}>
          <label className="inline">
            <Checkbox
              label={c.confirmed}
              checked={confirmed}
              onChange={setConfirmed}
            />
            <span>{c.confirmed}</span>
          </label>
        </fieldset>
        {save.error && <p role="alert">{save.error.message}</p>}
        {write && (
          <Button type="submit" disabled={save.isPending}>
            {c.save}
          </Button>
        )}
      </form>
    </Card>
  );
}
function AttributeForm({
  attr,
  core,
  done,
}: {
  attr: Data["attributes"][number];
  core: Data["core"];
  done: () => void;
}) {
  const [effective, setEffective] = useState(
    attr.effective_on ?? new Date().toISOString().slice(0, 10),
  );
  const [source, setSource] = useState(attr.source_kind ?? "manual");
  const [value, setValue] = useState(
    String(attr.value ?? (attr.value_type === "boolean" ? "false" : "")),
  );
  const [key] = useState(crypto.randomUUID());
  const save = useCatalogMutation(
    (form: FormData) =>
      catalogResult(
        api.PUT("/v3/products/catalog/items/{identity}/attributes/{key}", {
          params: { path: { identity: core.id, key: attr.key } },
          body: {
            version: attr.version,
            sku_version: core.version,
            value:
              attr.value_type === "integer"
                ? Number(value)
                : attr.value_type === "boolean"
                  ? value === "true"
                  : value,
            owner_role: attr.owner_role,
            source_kind: source,
            source_ref: String(form.get("reference")),
            effective_on: effective,
            idempotency_key: key,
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
        save.mutate(new FormData(e.currentTarget));
      }}
    >
      {attr.value_type === "boolean" ? (
        <Select
          label={c.value}
          value={value}
          onChange={setValue}
          options={[
            { value: "true", label: c.yes },
            { value: "false", label: c.no },
          ]}
        />
      ) : (
        <Input
          label={c.value}
          type={attr.value_type === "integer" ? "number" : "text"}
          value={value}
          required
          onChange={(e) => setValue(e.target.value)}
        />
      )}
      <Select
        label={c.source}
        value={source}
        onChange={setSource}
        options={[...c.sources]}
      />
      <Input
        label={c.reference}
        name="reference"
        minLength={3}
        maxLength={200}
        defaultValue={attr.source_ref ?? ""}
        required
      />
      <PeriodPicker
        mode="date"
        label={c.effective}
        value={effective}
        onChange={setEffective}
        required
      />
      {save.error && <p role="alert">{save.error.message}</p>}
      <Button type="submit" disabled={!effective || save.isPending}>
        {c.save}
      </Button>
    </form>
  );
}
