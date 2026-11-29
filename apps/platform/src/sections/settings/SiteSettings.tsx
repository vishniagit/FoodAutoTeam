import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { toast } from "sonner";
import { api } from "../../api/client";
import { useAddressTab } from "../../experience/Navigation";
import { p12 } from "../../i18n/p12";
import { result, type Me } from "../../shell/model";
import { Tabs } from "../../ui/ContentTabs";
import { DateValue, Failure, Table } from "../../ui/Operations";
import { Dialog } from "../../ui/overlays";
import { Button, Card, Checkbox, Input } from "../../ui/primitives";
import { SiteAccess } from "./SiteAccess";
import { SiteProducts } from "./SiteProducts";
import { ShopSettings } from "./ShopSettings";
import {
  keys,
  providers,
  type SiteCategory,
  type SiteOptions,
} from "./site-model";
import "./site.css";

const panes = {
  access: "Подключение",
  shop: "Остатки и выгрузка",
  products: "Карточки товаров",
  categories: "Категории",
  facts: "Характеристики",
  reviews: "Отзывы",
  brand: "Бренд",
};
type Pane = keyof typeof panes;
export default function SiteSettings({ me }: { me: Me }) {
  const [active, setActive] = useAddressTab(
    Object.keys(panes) as Pane[],
    "access",
    "sitePane",
  );
  const query = useQuery({
    queryKey: keys,
    queryFn: () => result(api.GET("/v3/settings/site")),
  });
  const writable = me.permissions.includes("site.write");
  const options = query.data;
  return (
    <div className="stack dashboard-gap site-settings">
      {query.isPending && (
        <p role="status" aria-busy="true">
          Загружаем настройки интернет-магазина…
        </p>
      )}
      {query.error && <Failure error={query.error} />}
      {options && (
        <Tabs
          label={p12.settingsTabs.site}
          value={active}
          onChange={(value) => setActive(value as Pane)}
          items={Object.entries(panes).map(([value, label]) => ({
            value,
            label,
            content:
              active !== value ? undefined : (
                <div className="stack dashboard-gap site-pane">
                  {value === "access" && (
                    <SiteAccess options={options} writable={writable} />
                  )}
                  {value === "shop" && (
                    <ShopSettings options={options} writable={writable} />
                  )}
                  {value === "products" && (
                    <SiteProducts
                      categories={options.categories}
                      writable={writable}
                      canTag={me.permissions.includes("catalog.write")}
                    />
                  )}
                  {value === "categories" && (
                    <Categories rows={options.categories} writable={writable} />
                  )}
                  {value === "facts" && (
                    <Profile
                      key={options.profile.version}
                      options={options}
                      writable={writable}
                      kind="facts"
                    />
                  )}
                  {value === "reviews" && <Reviews writable={writable} />}
                  {value === "brand" && (
                    <Profile
                      key={options.profile.version}
                      options={options}
                      writable={writable}
                      kind="brand"
                    />
                  )}
                </div>
              ),
          }))}
        />
      )}
    </div>
  );
}

function Categories({
  rows,
  writable,
}: {
  rows: SiteCategory[];
  writable: boolean;
}) {
  const [editor, setEditor] = useState<SiteCategory | "new" | null>(null);
  return (
    <Card
      title="Категории магазина"
      aside={
        writable && (
          <Button onClick={() => setEditor("new")}>Добавить категорию</Button>
        )
      }
    >
      <Table
        label="Категории магазина"
        headings={[
          "Название",
          "Адрес",
          "Порядок",
          "Видимость",
          ...(writable ? ["Действия"] : []),
        ]}
      >
        {rows.map((row) => (
          <tr key={row.id}>
            <th scope="row">{row.name}</th>
            <td>{row.slug}</td>
            <td>{row.sort}</td>
            <td>{row.hidden ? "Скрыта" : "Видна"}</td>
            {writable && (
              <td>
                <Button size="compact" onClick={() => setEditor(row)}>
                  Изменить
                </Button>
              </td>
            )}
          </tr>
        ))}
      </Table>
      {editor && (
        <CategoryEditor
          row={editor === "new" ? undefined : editor}
          close={() => setEditor(null)}
        />
      )}
    </Card>
  );
}

function CategoryEditor({
  row,
  close,
}: {
  row?: SiteCategory;
  close: () => void;
}) {
  const client = useQueryClient();
  const [draft, setDraft] = useState(() =>
    row
      ? {
          name: row.name,
          slug: row.slug,
          sort: row.sort,
          hidden: row.hidden,
          version: row.version,
        }
      : { name: "", slug: "", sort: 0, hidden: false, version: 0 },
  );
  const save = useMutation({
    mutationFn: () =>
      row
        ? result(
            api.PUT("/v3/settings/site/categories/{identity}", {
              params: { path: { identity: row.id } },
              body: draft,
            }),
          )
        : result(api.POST("/v3/settings/site/categories", { body: draft })),
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: keys });
      close();
    },
  });
  return (
    <Dialog
      open
      onOpenChange={(v) => !v && close()}
      title={row ? "Изменить категорию" : "Добавить категорию"}
      description="Один товар может быть в нескольких категориях."
    >
      <form
        className="stack"
        onSubmit={(e) => {
          e.preventDefault();
          save.mutate();
        }}
      >
        <Input
          label="Название категории"
          required
          maxLength={120}
          value={draft.name}
          onChange={(e) => setDraft({ ...draft, name: e.target.value })}
        />
        <Input
          label="Адрес категории"
          required
          pattern="[a-z0-9]+(?:-[a-z0-9]+)*"
          maxLength={160}
          value={draft.slug}
          onChange={(e) => setDraft({ ...draft, slug: e.target.value })}
        />
        <Input
          label="Порядок"
          type="number"
          min={-10000}
          max={10000}
          value={draft.sort}
          onChange={(e) =>
            setDraft({ ...draft, sort: e.target.valueAsNumber || 0 })
          }
        />
        <label className="site-check">
          <Checkbox
            label="Скрыть категорию"
            checked={draft.hidden}
            onChange={(hidden) => setDraft({ ...draft, hidden })}
          />
          Скрыть категорию
        </label>
        {save.error && <Failure error={save.error} />}
        <Button variant="primary" type="submit" busy={save.isPending}>
          Сохранить категорию
        </Button>
      </form>
    </Dialog>
  );
}

function Profile({
  options,
  writable,
  kind,
}: {
  options: SiteOptions;
  writable: boolean;
  kind: "facts" | "brand";
}) {
  const client = useQueryClient();
  const [draft, setDraft] = useState(options.profile);
  const save = useMutation({
    mutationFn: () =>
      result(api.PUT("/v3/settings/site/profile", { body: draft })),
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: keys });
      toast.success("Настройки сохранены");
    },
  });
  return (
    <Card
      title={
        kind === "brand" ? "Бренд для магазина" : "Характеристики для магазина"
      }
    >
      <form
        className="stack"
        onSubmit={(e) => {
          e.preventDefault();
          save.mutate();
        }}
      >
        {kind === "brand" ? (
          <>
            <Input
              label="Название бренда"
              maxLength={120}
              readOnly={!writable}
              value={draft.brand}
              onChange={(e) => setDraft({ ...draft, brand: e.target.value })}
            />
            {Object.entries(providers).map(([name, label]) => {
              const provider = name as keyof typeof providers;
              return (
                <Input
                  key={provider}
                  label={`Страница бренда · ${label}`}
                  type="url"
                  maxLength={1500}
                  readOnly={!writable}
                  value={draft.links[provider] ?? ""}
                  onChange={(e) =>
                    setDraft({
                      ...draft,
                      links: { ...draft.links, [provider]: e.target.value },
                    })
                  }
                />
              );
            })}
          </>
        ) : (
          <div className="site-pair">
            <div className="stack">
              <h3>В магазине</h3>
              {draft.facts.length ? (
                draft.facts.map((name) => (
                  <div className="site-actions" key={name}>
                    <span>{name}</span>
                    {writable && (
                      <Button
                        size="compact"
                        type="button"
                        aria-label={`Убрать ${name}`}
                        onClick={() =>
                          setDraft({
                            ...draft,
                            facts: draft.facts.filter(
                              (value) => value !== name,
                            ),
                          })
                        }
                      >
                        Убрать
                      </Button>
                    )}
                  </div>
                ))
              ) : (
                <p className="muted">Список пуст.</p>
              )}
            </div>
            <div className="stack">
              <h3>Найдены в карточках</h3>
              {options.characteristics.map(({ name, count, allowed }) => (
                <div className="site-actions" key={name}>
                  <span>
                    {name} · {count}
                  </span>
                  {!allowed ? (
                    <small className="muted">Служебное поле</small>
                  ) : (
                    writable && (
                      <Button
                        size="compact"
                        type="button"
                        aria-label={`Добавить ${name}`}
                        disabled={
                          draft.facts.includes(name) || draft.facts.length >= 50
                        }
                        onClick={() =>
                          setDraft({ ...draft, facts: [...draft.facts, name] })
                        }
                      >
                        Добавить
                      </Button>
                    )
                  )}
                </div>
              ))}
            </div>
          </div>
        )}
        {save.error && <Failure error={save.error} />}
        {writable && (
          <Button variant="primary" type="submit" busy={save.isPending}>
            Сохранить
          </Button>
        )}
      </form>
    </Card>
  );
}

function Reviews({ writable }: { writable: boolean }) {
  const client = useQueryClient();
  const [offset, setOffset] = useState(0);
  const query = useQuery({
    queryKey: [...keys, "reviews", offset],
    queryFn: () =>
      result(
        api.GET("/v3/settings/site/reviews", { params: { query: { offset } } }),
      ),
  });
  const save = useMutation({
    mutationFn: (row: NonNullable<typeof query.data>[number]) =>
      result(
        api.PUT("/v3/settings/site/reviews/{identity}", {
          params: { path: { identity: row.id } },
          body: { version: row.version, hidden: !row.hidden },
        }),
      ),
    onSuccess: () =>
      client.invalidateQueries({ queryKey: [...keys, "reviews"] }),
  });
  return (
    <Card title="Отзывы для магазина">
      {(query.error || save.error) && (
        <Failure error={query.error || save.error} />
      )}
      {query.isPending && <p role="status">Загружаем отзывы…</p>}
      {query.data?.length === 0 && (
        <p className="muted">Нет отзывов, подходящих для публикации.</p>
      )}
      {!!query.data?.length && (
        <div className="site-reviews">
          {query.data.map((row) => (
            <article key={row.id} className="site-review stack">
              <strong>{row.review.product.title}</strong>
              <div className="muted">
                {providers[row.review.provider]} · {row.review.rating}/5 ·{" "}
                <DateValue value={row.review.date} />
                {row.hidden && " · скрыт"}
              </div>
              {row.review.text && <p>{row.review.text}</p>}
              {row.review.pros && <p>Плюсы · {row.review.pros}</p>}
              {row.review.cons && <p>Минусы · {row.review.cons}</p>}
              {writable && (
                <Button
                  size="compact"
                  busy={save.isPending && row.id === save.variables?.id}
                  onClick={() => save.mutate(row)}
                >
                  {row.hidden ? "Вернуть в магазин" : "Скрыть из магазина"}
                </Button>
              )}
            </article>
          ))}
        </div>
      )}
      {(offset > 0 || query.data?.length === 100) && (
        <div className="site-actions">
          <Button disabled={!offset} onClick={() => setOffset(offset - 100)}>
            Предыдущая страница
          </Button>
          <Button
            disabled={query.data?.length !== 100}
            onClick={() => setOffset(offset + 100)}
          >
            Следующая страница
          </Button>
        </div>
      )}
    </Card>
  );
}
