import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../api/client";
import { Button, Checkbox, Input, Select } from "../../ui/primitives";
import { SidePanel } from "../../ui/SidePanel";
import { NavIcon } from "../../ui/NavIcon";
import { f } from "./copy";
import { n8 as t } from "./n8-copy";
import { articleCatalog, monthlyArticles, type MonthArticle } from "./n8-model";
import {
  canEditMonth,
  exactAmount,
  FinanceError,
  monthLabel,
  response,
  text,
  type PnlMonth,
} from "./model";
import { Failure, financeKey, State, useWrite } from "./shared";
import "./n8.css";
const catalogKey = [...financeKey, "pnl-articles"];
function useCatalog(enabled = true) {
  return useQuery({
    queryKey: catalogKey,
    enabled,
    queryFn: async () =>
      articleCatalog(await response(api.GET("/v3/pnl/articles"))),
  });
}
export default function PnlArticles({
  month,
  writable,
}: {
  month: PnlMonth;
  writable: boolean;
}) {
  const [panel, setPanel] = useState<"catalog" | "month" | null>(null);
  const query = useCatalog(!!panel);
  const editable = writable && canEditMonth(month);
  return (
    <>
      <div className="n8-actions">
        <Button onClick={() => setPanel("catalog")}>
          <NavIcon id="finance" />
          {t.catalog}
        </Button>
        {editable && (
          <Button onClick={() => setPanel("month")}>
            {monthlyArticles(month).length ? t.editMonth : t.add}
          </Button>
        )}
        {month.status === "closed" && (
          <span className="small muted">{t.closed}</span>
        )}
      </div>
      <SidePanel
        open={!!panel}
        close={() => setPanel(null)}
        title={panel === "month" ? t.monthArticles : t.catalog}
        description={
          panel === "month"
            ? `${monthLabel(month.month)}. ${t.monthHint}`
            : t.catalogHint
        }
        icon={<NavIcon id="finance" />}
      >
        <State query={query} />
        {query.data &&
          (panel === "catalog" ? (
            <Catalog catalog={query.data} writable={writable} />
          ) : panel === "month" && editable ? (
            <MonthEditor
              key={month.month}
              month={month}
              catalog={query.data}
              done={() => setPanel(null)}
            />
          ) : panel === "month" ? (
            <p>{t.closed}</p>
          ) : null)}
      </SidePanel>
    </>
  );
}
type CatalogData = ReturnType<typeof articleCatalog>;
function Catalog({
  catalog,
  writable,
}: {
  catalog: CatalogData;
  writable: boolean;
}) {
  const [name, setName] = useState(""),
    [parent, setParent] = useState("");
  const create = useWrite(
    () =>
      response(
        api.POST("/v3/pnl/articles", {
          body: { name: name.trim(), parent_code: parent },
        }),
      ),
    () => setName(""),
  );
  return (
    <div className="stack">
      {!catalog.items.length && <p className="muted">{t.emptyCatalog}</p>}
      {catalog.parents
        .filter((parent) =>
          catalog.items.some((item) => item.parent_code === parent.code),
        )
        .map((parent) => (
          <section key={parent.code} className="stack">
            <h3>{parent.label}</h3>
            {catalog.items
              .filter((item) => item.parent_code === parent.code)
              .map((item) => (
                <CatalogItem
                  key={`${item.id}:${item.version}`}
                  item={item}
                  writable={writable}
                />
              ))}
          </section>
        ))}
      {writable && (
        <form
          className="stack"
          aria-label={t.create}
          onSubmit={(event) => {
            event.preventDefault();
            create.mutate();
          }}
        >
          <h3>{t.create}</h3>
          <Input
            label={t.name}
            required
            maxLength={160}
            value={name}
            onChange={(event) => setName(event.target.value)}
          />
          <Select
            label={t.parent}
            value={parent}
            onChange={setParent}
            options={catalog.parents.map((parent) => ({
              value: parent.code,
              label: parent.label,
            }))}
          />
          <Button
            type="submit"
            disabled={!name.trim() || !parent || create.isPending}
          >
            {t.create}
          </Button>
          <Failure error={create.error} />
        </form>
      )}
    </div>
  );
}
function CatalogItem({
  item,
  writable,
}: {
  item: CatalogData["items"][number];
  writable: boolean;
}) {
  const [editing, setEditing] = useState(false),
    [name, setName] = useState(item.name);
  const save = useWrite(
    (active: boolean) =>
      response(
        api.PATCH("/v3/pnl/articles/{identity}", {
          params: { path: { identity: item.id } },
          body: { version: item.version, name: name.trim(), active },
        }),
      ),
    () => setEditing(false),
  );
  return (
    <div className="stack n8-catalog-item">
      {editing ? (
        <Input
          label={t.name}
          required
          maxLength={160}
          value={name}
          onChange={(event) => setName(event.target.value)}
        />
      ) : (
        <strong>
          {item.name}
          {!item.active && ` · ${t.hidden}`}
        </strong>
      )}
      {writable && (
        <div className="n8-actions">
          {editing ? (
            <>
              <Button
                disabled={!name.trim() || save.isPending}
                onClick={() => save.mutate(item.active)}
              >
                {f.save}
              </Button>
              <Button
                disabled={save.isPending}
                onClick={() => {
                  setName(item.name);
                  setEditing(false);
                }}
              >
                {f.cancel}
              </Button>
            </>
          ) : (
            <Button onClick={() => setEditing(true)}>{t.rename}</Button>
          )}
          <Button
            disabled={save.isPending}
            onClick={() => save.mutate(!item.active)}
          >
            {item.active ? t.hide : t.restore}
          </Button>
        </div>
      )}
      <Failure error={save.error} />
    </div>
  );
}
export function MonthEditor({
  month,
  catalog,
  done,
}: {
  month: PnlMonth;
  catalog: CatalogData;
  done: () => void;
}) {
  // Keep the original CAS snapshot until explicit reload, including after a background refresh.
  const [snapshot, setSnapshot] = useState(month);
  const [items, setItems] = useState(() => monthlyArticles(month));
  const [article, setArticle] = useState("");
  const client = useQueryClient();
  const reload = useWrite(
    async () => {
      const data = await response(
        api.GET("/v3/pnl", {
          params: { query: { months: snapshot.month, fresh: true } },
        }),
      );
      return data.months.find((item) => item.month === snapshot.month)!;
    },
    (data) => {
      setSnapshot(data);
      setItems(monthlyArticles(data));
      save.reset();
    },
  );
  const save = useWrite(
    () =>
      response(
        api.PUT("/v3/pnl/{month}/articles", {
          params: { path: { month: snapshot.month } },
          body: {
            version: snapshot.version,
            source_hash: snapshot.source_hash,
            items: items.map((item) => ({
              ...item,
              amount: exactAmount(text(item.amount, "")),
            })),
          },
        }),
      ),
    done,
  );
  const patch = (index: number, update: Partial<MonthArticle>) =>
    setItems((old) =>
      old.map((item, i) =>
        i === index
          ? { ...item, ...update, verified: update.verified ?? false }
          : item,
      ),
    );
  const busy = save.isPending || reload.isPending;
  if (!canEditMonth(month) || !canEditMonth(snapshot)) return <p>{t.closed}</p>;
  return (
    <form
      className="stack"
      aria-label={t.monthArticles}
      onSubmit={(event) => {
        event.preventDefault();
        save.mutate();
      }}
    >
      <fieldset className="stack n8-fields" disabled={busy}>
        {items.map((item, index) => {
          const row = snapshot.rows.find(
            (row) => row.code === `custom:${item.article_id}`,
          );
          const definition = catalog.items.find(
            (entry) => entry.id === item.article_id,
          );
          const parent = snapshot.rows.find(
            (parent) =>
              parent.code === (row?.parent_code || definition?.parent_code),
          );
          const proof = parent?.source_proof ?? null;
          return (
            <section key={item.article_id} className="stack n8-month-item">
              <h3>{row?.label || definition?.name || item.article_id}</h3>
              <p className="small muted">{parent?.label}</p>
              <Select
                label={t.effect}
                value={item.effect}
                onChange={(effect) =>
                  patch(index, { effect: effect as MonthArticle["effect"] })
                }
                options={[
                  { value: "detail", label: t.detail },
                  { value: "additional", label: t.additional },
                ]}
              />
              <Input
                label={f.amount}
                inputMode="decimal"
                value={item.amount ?? ""}
                onChange={(event) =>
                  patch(index, { amount: event.target.value })
                }
                required
              />
              <Input
                label={t.basis}
                value={item.source_note}
                minLength={3}
                maxLength={1000}
                required
                onChange={(event) =>
                  patch(index, { source_note: event.target.value })
                }
              />
              <fieldset className="n8-fields" disabled={!proof}>
                <label className="p6-check">
                  <Checkbox
                    label={t.verified}
                    checked={item.verified}
                    onChange={(verified) =>
                      patch(index, { verified, source_proof: proof })
                    }
                  />
                  {t.verified}
                </label>
              </fieldset>
              <Button
                type="button"
                onClick={() =>
                  setItems((old) => old.filter((_, i) => i !== index))
                }
              >
                {t.remove}
              </Button>
            </section>
          );
        })}
        <Select
          label={t.article}
          value={article}
          onChange={setArticle}
          options={catalog.items
            .filter(
              (entry) =>
                entry.active &&
                !items.some((item) => item.article_id === entry.id),
            )
            .map((entry) => ({
              value: entry.id,
              label: `${entry.name} · ${catalog.parents.find((parent) => parent.code === entry.parent_code)?.label ?? ""}`,
            }))}
        />
        <Button
          type="button"
          disabled={!article || items.length >= 100}
          onClick={() => {
            const entry = catalog.items.find((entry) => entry.id === article)!;
            setItems((old) => [
              ...old,
              {
                article_id: entry.id,
                catalog_version: entry.version,
                effect: "detail",
                amount: "",
                source_note: "",
                verified: false,
                source_proof: null,
              },
            ]);
            setArticle("");
          }}
        >
          {t.add}
        </Button>
        <Button
          type="submit"
          variant="primary"
          disabled={
            busy ||
            (save.error instanceof FinanceError && save.error.status === 409) ||
            items.some(
              (item) =>
                exactAmount(text(item.amount, "")) === null ||
                item.source_note.trim().length < 3,
            )
          }
        >
          {t.saveMonth}
        </Button>
      </fieldset>
      {save.error instanceof FinanceError && save.error.status === 409 ? (
        <p role="alert">{t.conflict}</p>
      ) : (
        <Failure error={save.error} />
      )}
      {(save.error || reload.error) && (
        <Button
          type="button"
          disabled={busy}
          onClick={() => {
            void client.invalidateQueries({ queryKey: catalogKey });
            reload.mutate();
          }}
        >
          {t.reload}
        </Button>
      )}
      <Failure error={reload.error} />
    </form>
  );
}
