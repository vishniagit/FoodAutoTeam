import { FieldHelp } from "../../help/FieldHelp";
import { fieldHelp } from "../../help/field-copy";
import { blockTitle, layoutCopy } from "../../experience/layout-copy";
import { ScreenLayout, ScreenBlock } from "../../experience/ScreenLayout";
import { FormSection } from "../../ui/primitives";
import { TableRows } from "../../ui/TableRows";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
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
import { QueryState } from "../../shell/Screens";
import { c } from "./catalog-copy";
import { p } from "./copy";
import { catalogResult, type CatalogOffer } from "./catalog-model";
import { ChoicePicker, useCatalogMutation } from "./catalog-shared";
import { date } from "../../lib/format";
export function OfferManager({ me }: { me: Me }) {
  const [q, setQ] = useState("");
  // Linked offers are hidden by default: the screen opens on what still needs a decision.
  const [state, setState] = useState<"unlinked" | "all" | "linked">("unlinked");
  const [offset, setOffset] = useState(0);
  const [selected, setSelected] = useState<string[]>([]);
  const [editing, setEditing] = useState<{
    mode: "link" | "unlink" | "create" | "history";
    rows: CatalogOffer[];
  } | null>(null);
  const query = useQuery({
    queryKey: ["platform", "products", "catalog", "offers", q, state, offset],
    queryFn: () =>
      catalogResult(
        api.GET("/v3/products/catalog/offers", {
          params: { query: { q, offset, state } },
        }),
      ),
    staleTime: 60_000,
  });
  const write = me.permissions.includes("catalog.write");
  return (
    <ScreenLayout page="products:matching">
      <ScreenBlock
        id="details"
        title={blockTitle(c.offers, layoutCopy.details)}
      >
        <Card title={c.offers}>
      <Toolbar>
        <Input
          label={c.searchOffers}
          placeholder={c.searchOffers}
          value={q}
          onChange={(e) => {
            setQ(e.target.value);
            setOffset(0);
            setSelected([]);
          }}
        />
        <Select
          label={c.show}
          value={state}
          onChange={(v) => {
            setState(v as typeof state);
            setOffset(0);
            setSelected([]);
          }}
          options={[...c.states]}
        />
        {write && (
          <Button
            disabled={!selected.length}
            onClick={() =>
              setEditing({
                mode: "link",
                rows: query.data!.items.filter((r) =>
                      selected.includes(r.id),
                    ),
                  })
            }
          >
            {c.bulk} · {selected.length}
          </Button>
        )}
      </Toolbar>
      {write && (
        <Button
          disabled={!selected.length}
          onClick={() =>
            setEditing({
              mode: "unlink",
              rows: query.data!.items.filter((r) =>
                    selected.includes(r.id),
                  ),
                })
          }
        >
          {c.bulkUnlink}
        </Button>
      )}
      {!write && <p className="muted">{c.noRights}</p>}
      <QueryState
        pending={query.isPending}
        error={query.error}
        retry={() => void query.refetch()}
      />
      <div className="table-scroll" tabIndex={0}>
        <TableRows tableId="products.offers" caption={c.offers}
              headings={
                <>
                  <tr>
              {write && <th>{c.selected}</th>}
              <th>{p.market}</th>
              <th>{p.article}</th>
              <th>{p.title}</th>
              <th>{c.target}</th>
              <th>{c.mode}</th>
            </tr>
                </>
              }
            >
              {query.data?.items.map((r) => (
              <tr key={r.id}>
                {write && (
                  <td>
                    <Checkbox
                      label={`${p.select} ${r.name || r.external_sku}`}
                      checked={selected.includes(r.id)}
                      onChange={(v) =>
                        setSelected((old) =>
                          v ? [...old, r.id] : old.filter((id) => id !== r.id),
                        )
                      }
                    />
                  </td>
                )}
                <td>
                  {p.providers[r.provider as keyof typeof p.providers] ??
                    r.provider}
                </td>
                <td>{r.article || r.external_sku}</td>
                <td>{r.name || c.missing}</td>
                <td>
                  {r.sku_id ? r.sku_name || c.missing : c.unlinked}
                  {r.suggestions.map((s) => (
                    <div key={s.id}>
                      <small title={c.suggestion}>
                        {s.code} · {s.name}
                      </small>
                    </div>
                  ))}
                </td>
                <td>
                  <div className="inline">
                    {write && (
                      <>
                        <Button
                          size="compact"
                          onClick={() =>
                            setEditing({ mode: "link", rows: [r] })
                          }
                        >
                          {c.link}
                        </Button>
                        {r.sku_id ? (
                          <Button
                            size="compact"
                            onClick={() =>
                              setEditing({ mode: "unlink", rows: [r] })
                            }
                          >
                            {c.unlink}
                          </Button>
                        ) : (
                          <Button
                            size="compact"
                            onClick={() =>
                              setEditing({ mode: "create", rows: [r] })
                            }
                          >
                            {c.create}
                          </Button>
                        )}
                      </>
                    )}
                    <Button
                      size="compact"
                      variant="ghost"
                      onClick={() => setEditing({ mode: "history", rows: [r] })
                        }
                      >
                      {c.history}
                    </Button>
                  </div>
                </td>
              </tr>
            ))}
          </TableRows>
      </div>
      {query.data?.items.length === 0 && (
        <p>{state === "unlinked" && !q && offset === 0 ? c.allLinked : c.noOffers}</p>
      )}
      <div className="inline">
        {offset > 0 && (
          <Button
            onClick={() => {
              setOffset(offset - 25);
              setSelected([]);
            }}
          >
            {c.previous}
          </Button>
        )}
        {query.data?.has_more && (
          <Button
            onClick={() => {
              setOffset(offset + 25);
              setSelected([]);
            }}
          >
            {c.next}
          </Button>
        )}
      </div>
      <Dialog
        open={!!editing}
        onOpenChange={(open) => {
          if (!open) setEditing(null);
        }}
        title={
          editing?.mode === "history"
            ? c.history
            : editing?.mode === "create"
              ? c.createTitle
              : c.confirmAction
        }
        description={editing?.mode === "unlink" ? c.unlinkHint : c.linkHint}
      >
        {editing && (
          <OfferAction
            key={`${editing.mode}:${editing.rows.map((r) => r.id).join()}`}
            {...editing}
            done={() => {
              setEditing(null);
              setSelected([]);
            }}
          />
        )}
      </Dialog>
    </Card>
      </ScreenBlock>
    </ScreenLayout>
  );
}
function OfferAction({
  mode,
  rows,
  done,
}: {
  mode: "link" | "unlink" | "create" | "history";
  rows: CatalogOffer[];
  done: () => void;
}) {
  const first = rows[0];
  const [sku, setSku] = useState(
    first.sku_id || first.suggestions[0]?.id || "",
  );
  const [packaging, setPackaging] = useState(
    first.packaging === "single" ? "product" : (first.packaging ?? "product"),
  );
  const [factor, setFactor] = useState(first.unit_factor ?? 1);
  const choices = useQuery({
    queryKey: ["platform", "products", "catalog", "choice", sku],
    enabled: mode === "link" && !!sku,
    queryFn: () =>
      catalogResult(
        api.GET("/v3/products/catalog/items/{identity}/data", {
          params: { path: { identity: sku } },
        }),
      ),
  });
  const history = useQuery({
    queryKey: ["platform", "products", "catalog", "offer-history", first.id],
    enabled: mode === "history",
    queryFn: () =>
      catalogResult(
        api.GET("/v3/products/catalog/offers/{identity}/history", {
          params: { path: { identity: first.id } },
        }),
      ),
  });
  const mutation = useCatalogMutation(async (form: FormData) => {
    if (mode === "unlink")
      return catalogResult(
        api.POST("/v3/products/catalog/offers/unlink", {
          body: {
            items: rows.map((r) => ({ offer_id: r.id, version: r.version })),
          },
        }),
      );
    if (mode === "create")
      return catalogResult(
        api.POST("/v3/products/catalog/offers/{identity}/create", {
          params: { path: { identity: first.id } },
          body: {
            version: first.version,
            packaging: "product",
            unit_factor: 1,
            product: {
              code: String(form.get("code")),
              name: String(form.get("name")),
              category: String(form.get("category")),
              brand: String(form.get("brand")),
              ean: String(form.get("ean")) || null,
              price: String(form.get("price")),
              cost: String(form.get("cost")),
              channels: [],
              stock: 0,
            },
          },
        }),
      );
    return catalogResult(
      api.PUT("/v3/products/catalog/offers/mapping", {
        body: {
          items: rows.map((r) => ({
            offer_id: r.id,
            version: r.version,
            sku_id: sku,
            sku_version: choices.data!.core.version,
            packaging: packaging as "product",
            unit_factor: factor,
          })),
        },
      }),
    );
  }, done);
  if (mode === "history")
    return (
      <div className="stack">
        <QueryState
          pending={history.isPending}
          error={history.error}
          retry={() => void history.refetch()}
        />
        {history.data?.items.map((r, i) => (
          <p key={i}>
            {date(r.at)} · {r.actor} ·{" "}
            {r.action.endsWith("unlinked") ? c.unlink : c.link} ·{" "}
            {r.sku_label ?? c.missing}
          </p>
        ))}
        {history.data?.items.length === 0 && <p>{c.historyEmpty}</p>}
      </div>
    );
  return (
    <form
      className="stack"
      onSubmit={(e) => {
        e.preventDefault();
        mutation.mutate(new FormData(e.currentTarget));
      }}
    >
      <FormSection>
        {mode === "link" && first.unit_factor == null && (
          <p>{c.unknownUnits}</p>
        )}
        {mode === "link" && (
          <>
            <ChoicePicker
              value={sku}
              onChange={setSku}
              initial={
                first.sku_id
                  ? { id: first.sku_id, name: first.sku_name || first.sku_id }
                  : first.suggestions[0]
              }
            />
            <Select
              label={c.packaging} labelAside={<FieldHelp title={c.packaging} text={fieldHelp.packaging} />}
              value={packaging}
              onChange={setPackaging}
              options={[...c.packOptions]}
            />
            <Input
              label={c.factor} labelAside={<FieldHelp title={c.factor} text={fieldHelp.multiple} />}
              type="number"
              min={1}
              max={10000}
              value={factor}
              onChange={(e) => setFactor(Number(e.target.value))}
            />
          </>
        )}
        {mode === "create" && (
          <>
            {[
              ["code", p.code, first.article],
              ["name", p.title, first.name],
              ["category", p.category, ""],
              ["brand", p.brand, ""],
              ["ean", "EAN-13", first.barcodes[0] ?? ""],
              ["price", p.price, ""],
              ["cost", p.cost, ""],
            ].map(([name, label, value]) => (
              <Input
                key={name}
                name={name}
                label={label}
                defaultValue={value}
                required={!["brand", "ean"].includes(name)}
                type={["price", "cost"].includes(name) ? "number" : "text"}
                step="0.01"
              />
            ))}
          </>
        )}
        {mutation.error && <p role="alert">{mutation.error.message}</p>}
        <Button
          type="submit"
          disabled={
            mutation.isPending ||
            (mode === "link" && (!sku || !choices.data || choices.isFetching))
          }
        >
          {mode === "unlink" ? c.unlink : c.save}
        </Button>
      </FormSection>
    </form>
  );
}
