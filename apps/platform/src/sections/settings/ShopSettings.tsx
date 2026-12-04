import { DataWarning } from "../../ui/DataWarning";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { toast } from "sonner";
import { api } from "../../api/client";
import { moneyWithoutKopecks } from "../../lib/format";
import { result } from "../../shell/model";
import { DateValue, Failure, Missing, Table } from "../../ui/Operations";
import { Dialog } from "../../ui/overlays";
import { Button, Card, Checkbox, Input } from "../../ui/primitives";
import { ShopWizard } from "./ShopWizard";
import {
  filterShop,
  shopFilters,
  type ShopBatch,
  type ShopProduct,
} from "./shop-model";
import { keys, type SiteOptions } from "./site-model";

type Filter = keyof typeof shopFilters;
type EditField = "reserve_units" | "max_units";
type Edit = { items: ShopProduct[]; field: EditField };
const fields: Record<EditField, string> = {
  reserve_units: "Резерв",
  max_units: "Максимум",
};
const queryKey = [...keys, "shop"];
const number = new Intl.NumberFormat("ru-RU").format;
const plural = new Intl.PluralRules("ru-RU");
function unlinked(count: number) {
  const agreement = { one: "артикул не связан", few: "артикула не связаны", many: "артикулов не связаны", other: "артикула не связаны", zero: "артикулов не связаны", two: "артикула не связаны" };
  return `${number(count)} ${agreement[plural.select(count)]} с товаром`;
}

const warehouseHref = "/supply?tab=warehouse";

export function ShopSettings({
  options,
  writable,
}: {
  options: SiteOptions;
  writable: boolean;
}) {
  const [query, setQuery] = useState("");
  const [filters, setFilters] = useState<Set<Filter>>(new Set());
  const [selection, setSelection] = useState<Set<string>>(new Set());
  const [edit, setEdit] = useState<Edit | null>(null);
  const [wizard, setWizard] = useState(false);
  const cache = useQueryClient();
  const state = useQuery({
    queryKey,
    queryFn: () => result(api.GET("/v3/settings/site/shop")),
  });
  const clients = useQuery({
    queryKey: [...keys, "clients"],
    queryFn: () => result(api.GET("/v3/settings/site/clients")),
    enabled: writable,
  });
  const connected = Array.isArray(clients.data) && clients.data.some((key) => key.purpose === "shop" &&
    !key.revoked_at && (!key.expires_at || Date.parse(key.expires_at) > Date.now()));
  const save = useMutation({
    mutationFn: (body: ShopBatch) =>
      result(api.PUT("/v3/settings/site/shop/products", { body })),
    onSuccess: async ({ count }) => {
      await cache.invalidateQueries({ queryKey });
      setEdit(null);
      toast.success(`Изменено товаров: ${number(count)}`);
    },
    onError: () => void cache.invalidateQueries({ queryKey }),
  });
  const data = state.data;
  const products = filterShop(data?.items ?? [], query, filters);
  const chosen = products.filter((item) => selection.has(item.id));
  const batch = (items: ShopProduct[], change: Omit<ShopBatch, "items">) => {
    save.mutate({
      items: items.map(({ id, version }) => ({ id, version })),
      ...change,
    });
  };
  const startEdit = (items: ShopProduct[], field: EditField) => {
    save.reset();
    setEdit({ items, field });
  };

  return (
    <>
      <Card
        title="Остатки и выгрузка"
        aside={
          writable && (
            <Button variant="primary" onClick={() => setWizard(true)}>
              {connected ? "Создать ещё один ключ для магазина" : "Подключить магазин"}
            </Button>
          )
        }
      >
        {state.isPending && (
          <p role="status" aria-busy="true">
            Читаем данные для магазина…
          </p>
        )}
        {state.error && <Failure error={state.error} />}
        {data && (
          <dl className="site-controls shop-summary">
            <div>
              <dt>Товаров в выгрузке для магазина</dt>
              <dd>{number(data.exported_count)}</dd>
            </div>
            <div>
              <dt>
                <a href={warehouseHref}>Остатки 1С</a>
              </dt>
              <dd>
                {data.snapshot ? (
                  <>
                    <DateValue value={data.snapshot.as_of} /> ·{" "}
                    {data.snapshot.stale ? "устарели" : "актуальны"}
                  </>
                ) : (
                  "Нет данных: склад ещё не передал остатки."
                )}
              </dd>
              {data.snapshot && (
                <dd className="muted">
                  Получены <DateValue value={data.snapshot.received_at} time zone="Europe/Moscow" />
                </dd>
              )}
            </div>
            <div>
              <dt>
                <a href={warehouseHref}>Связь артикулов с товарами</a>
              </dt>
              <dd>
                {data.snapshot ? (
                  data.snapshot.articles_unmatched > 0
                    ? <><span>{unlinked(data.snapshot.articles_unmatched)}</span>{" · "}<a href={warehouseHref}>Связать</a></>
                    : "Все артикулы связаны"
                ) : (
                  <Missing reason="Склад ещё не передал остатки" />
                )}
              </dd>
            </div>
            <div>
              <dt>Источник цены</dt>
              <dd>
                <a href="/settings?tab=calculations&parameter=shop.price_source">
                  {data.price_source_label}
                </a>
              </dd>
            </div>
          </dl>
        )}
        {data && (!data.snapshot || data.snapshot.stale) && <DataWarning
          title={data.snapshot ? "Остатки 1С устарели" : "Нет данных об остатках 1С"}
          impact="Без свежих остатков наличие товаров в выгрузке магазина может отличаться от наличия на складе."
          action={<a href={warehouseHref}>Проверить остатки фулфилмента</a>}
        />}
      </Card>
      {data && (
        <Card title="Товары для магазина">
          <div className="stack">
            <Input
              label="Поиск по названию, коду или штрихкоду"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
            <div className="site-actions">
              {(Object.entries(shopFilters) as [Filter, string][]).map(
                ([key, label]) => (
                  <Checkbox
                    key={key}
                    label={label}
                    showLabel
                    checked={filters.has(key)}
                    onChange={(checked) => {
                      const next = new Set(filters);
                      if (checked) next.add(key);
                      else next.delete(key);
                      setFilters(next);
                    }}
                  />
                ),
              )}
            </div>
            {writable && products.length > 0 && (
              <Checkbox
                label="Выбрать все товары в списке"
                showLabel
                checked={chosen.length === products.length}
                onChange={(checked) => {
                  const next = new Set(selection);
                  for (const item of products) {
                    if (checked) next.add(item.id);
                    else next.delete(item.id);
                  }
                  setSelection(next);
                }}
              />
            )}
            {writable && chosen.length > 0 && (
              <div className="site-actions" aria-label="Массовые действия">
                <span>Выбрано: {number(chosen.length)}</span>
                <Button
                  disabled={save.isPending}
                  onClick={() => batch(chosen, { excluded: true })}
                >
                  Не выгружать
                </Button>
                <Button
                  disabled={save.isPending}
                  onClick={() => batch(chosen, { excluded: false })}
                >
                  Выгружать
                </Button>
                <Button
                  disabled={save.isPending}
                  onClick={() => startEdit(chosen, "reserve_units")}
                >
                  Задать резерв
                </Button>
                <Button
                  disabled={save.isPending}
                  onClick={() => startEdit(chosen, "max_units")}
                >
                  Задать максимум
                </Button>
              </div>
            )}
            {!edit && save.error && <Failure error={save.error} />}
            {products.length === 0 ? (
              <p role="status">Нет товаров по выбранным условиям.</p>
            ) : (
              <Table
                label="Товары для магазина"
                wide
                numericHeadings={[
                  "Остаток 1С",
                  "Уйдёт в магазин",
                  "Цена для магазина",
                  "Резерв",
                  "Максимум",
                ]}
                headings={[
                  ...(writable ? ["Выбор"] : []),
                  "Фото",
                  "Код",
                  "Штрихкод",
                  "Название",
                  "Статус",
                  "Остаток 1С",
                  "Вычеты",
                  "Уйдёт в магазин",
                  "Цена для магазина",
                  "Резерв",
                  "Максимум",
                  "Не выгружать",
                ]}
              >
                {products.map((item) => (
                  <tr key={item.id}>
                    {writable && (
                      <td>
                        <Checkbox
                          label={`Выбрать ${item.code}`}
                          checked={selection.has(item.id)}
                          onChange={(checked) => {
                            const next = new Set(selection);
                            if (checked) next.add(item.id);
                            else next.delete(item.id);
                            setSelection(next);
                          }}
                        />
                      </td>
                    )}
                    <td>
                      {item.photo_url ? (
                        <img
                          className="shop-photo"
                          alt=""
                          loading="lazy"
                          src={item.photo_url}
                        />
                      ) : (
                        <Missing reason="Нет фото товара" />
                      )}
                    </td>
                    <th scope="row">{item.code}</th>
                    <td>
                      {item.barcode ?? <Missing reason="Нет штрихкода" />}
                    </td>
                    <td>{item.name}</td>
                    <td>{item.status_label}</td>
                    <td className="numeric">
                      {item.fulfillment ? (
                        number(item.fulfillment.on_hand)
                      ) : (
                        <Missing reason="Склад ещё не передал остатки" />
                      )}
                    </td>
                    <td>
                      {item.fulfillment ? (
                        <QuantityExplanation item={item} />
                      ) : (
                        <Missing reason="Склад ещё не передал остатки" />
                      )}
                    </td>
                    <td className="numeric">
                      {item.excluded ? (
                        "Исключён"
                      ) : item.fulfillment ? (
                        <strong>{number(item.fulfillment.quantity)}</strong>
                      ) : (
                        <Missing reason="Склад ещё не передал остатки" />
                      )}
                    </td>
                    <td className="numeric">
                      {item.price == null ? (
                        <Missing reason="Цена отсутствует у выбранного источника или отключена" />
                      ) : (
                        moneyWithoutKopecks(item.price)
                      )}
                    </td>
                    {(["reserve_units", "max_units"] as const).map((field) => {
                      const value =
                        item[field] === null
                          ? field === "reserve_units"
                            ? "Общий"
                            : "Без лимита"
                          : number(item[field]);
                      return (
                        <td className="numeric" key={field}>
                          {writable ? (
                            <Button
                              size="compact"
                              aria-label={`${fields[field]} · ${item.code}: ${value}`}
                              onClick={() => startEdit([item], field)}
                            >
                              {value}
                            </Button>
                          ) : (
                            value
                          )}
                        </td>
                      );
                    })}
                    <td>
                      {writable ? (
                        <Checkbox
                          label={`Не выгружать ${item.code}`}
                          checked={item.excluded}
                          disabled={save.isPending}
                          onChange={(excluded) => batch([item], { excluded })}
                        />
                      ) : item.excluded ? (
                        "Да"
                      ) : (
                        "Нет"
                      )}
                    </td>
                  </tr>
                ))}
              </Table>
            )}
          </div>
        </Card>
      )}
      {edit && (
        <OverrideEditor
          edit={edit}
          pending={save.isPending}
          error={save.error}
          close={() => setEdit(null)}
          submit={(value) => {
            const current =
              data?.items.filter((item) =>
                edit.items.some(({ id }) => id === item.id),
              ) ?? [];
            batch(current, { [edit.field]: value });
          }}
        />
      )}
      {wizard && (
        <ShopWizard options={options} close={() => setWizard(false)} />
      )}
    </>
  );
}

function QuantityExplanation({ item }: { item: ShopProduct }) {
  const stock = item.fulfillment;
  if (!stock) return null;
  return (
    <details className="shop-reasons">
      <summary aria-label={`Почему столько · ${item.code}`}>
        Почему столько
      </summary>
      <ul>
        <li>Остатки 1С: {number(stock.on_hand)} шт.</li>
        {stock.deductions.map(({ reason, label, quantity }) => (
          <li key={reason}>
            {label}: −{number(quantity)} шт.
          </li>
        ))}
        {item.max_units !== null && (
          <li>Максимум для товара: {number(item.max_units)} шт.</li>
        )}
        <li>После вычетов и округления вниз: {number(stock.quantity)} шт.</li>
        {stock.assemblable != null && (
          <li>Отдельно можно собрать: {number(stock.assemblable)} шт.</li>
        )}
        {item.excluded && <li>Товар исключён из выгрузки.</li>}
      </ul>
    </details>
  );
}

function OverrideEditor({
  edit,
  pending,
  error,
  close,
  submit,
}: {
  edit: Edit;
  pending: boolean;
  error: unknown;
  close: () => void;
  submit: (value: number | null) => void;
}) {
  const [value, setValue] = useState(
    edit.items.length === 1 ? String(edit.items[0][edit.field] ?? "") : "",
  );
  const reserve = edit.field === "reserve_units";
  return (
    <Dialog
      open
      title={reserve ? "Задать резерв" : "Задать максимум"}
      onOpenChange={(open) => !open && close()}
      description={
        edit.items.length === 1
          ? edit.items[0].name
          : `Выбрано товаров: ${number(edit.items.length)}`
      }
    >
      <form
        className="stack"
        onSubmit={(event) => {
          event.preventDefault();
          submit(value === "" ? null : Number(value));
        }}
      >
        <Input
          label={reserve ? "Резерв, шт." : "Максимум, шт."}
          type="number"
          min={0}
          max={1000000}
          step={1}
          value={value}
          hint={
            reserve
              ? "Пустое поле возвращает общий резерв. Процентный резерв действует вместе с резервом в штуках."
              : "Пустое поле снимает ограничение."
          }
          onChange={(event) => setValue(event.target.value)}
        />
        <Failure error={error} />
        <Button type="submit" variant="primary" busy={pending}>
          Сохранить
        </Button>
      </form>
    </Dialog>
  );
}
