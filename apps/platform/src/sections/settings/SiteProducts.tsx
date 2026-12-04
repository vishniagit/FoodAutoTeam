import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { toast } from "sonner";
import { api } from "../../api/client";
import type { components } from "../../api/schema";
import { result } from "../../shell/model";
import { money } from "../../lib/format";
import { Dialog } from "../../ui/overlays";
import {
  Button,
  Card,
  Checkbox,
  Input,
  Select,
  Textarea,
} from "../../ui/primitives";
import { Failure, Table } from "../../ui/Operations";
import { TagAssignment } from "./ProductTags";
import {
  keys,
  presetProducts,
  productStatuses,
  providers,
  type SiteCategory,
  type SiteProductInput,
  type SiteProductRow,
} from "./site-model";

type Batch = components["schemas"]["SiteSettingsProductBatch"];
type Detail = components["schemas"]["SiteSettingsProductDetail"];

export function SiteProducts({
  categories,
  writable,
  canTag,
}: {
  categories: SiteCategory[];
  writable: boolean;
  canTag: boolean;
}) {
  const client = useQueryClient();
  const query = useQuery({
    queryKey: [...keys, "products"],
    queryFn: () => result(api.GET("/v3/settings/site/products")),
  });
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState("all");
  const [visibility, setVisibility] = useState("all");
  const [category, setCategory] = useState("all");
  const [selection, setSelection] = useState<string[]>([]);
  const [open, setOpen] = useState<string | null>(null);
  const [publishAll, setPublishAll] = useState(false);
  const [categoryPicker, setCategoryPicker] = useState(false);
  const [assignCategory, setAssignCategory] = useState("");
  const rows = useMemo(() => query.data?.items ?? [], [query.data]);
  const selected = rows.filter((row) => selection.includes(row.id));
  const filtered = rows.filter(
    (row) =>
      (!search.trim() ||
        `${row.name} ${row.code} ${row.title ?? ""}`
          .toLocaleLowerCase()
          .includes(search.trim().toLocaleLowerCase())) &&
      (status === "all" || row.status === status) &&
      (visibility === "all" ||
        (row.published && row.status !== "archived") ===
          (visibility === "visible")) &&
      (category === "all" || row.category_ids?.includes(category)),
  );
  const eligible = presetProducts(rows);
  const batch = useMutation({
    mutationFn: (body: Batch) =>
      result(api.POST("/v3/settings/site/products/batch", { body })),
    onSuccess: async (value) => {
      setPublishAll(false);
      setCategoryPicker(false);
      setSelection([]);
      await client.invalidateQueries({ queryKey: keys });
      toast.success(`Обновлено товаров: ${value.count}`);
    },
  });
  const mutate = (
    action: Batch["action"],
    list: SiteProductRow[],
    category_id?: string,
  ) =>
    batch.mutate({
      action,
      category_id,
      items: list.map(({ id, version }) => ({ id, version })),
    });
  const categoryOptions = categories.map((row) => ({
    label: row.name,
    value: row.id,
  }));
  return (
    <Card
      title="Карточки товаров"
      aside={
        writable && (
          <Button
            disabled={!eligible.length}
            onClick={() => {
              batch.reset();
              setPublishAll(true);
            }}
          >
            Опубликовать все активные с карточками
          </Button>
        )
      }
    >
      <div className="site-controls">
        <Input
          label="Поиск товаров"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
        <Select
          label="Статус товара"
          value={status}
          onChange={setStatus}
          options={[
            { value: "all", label: "Все статусы" },
            ...Object.entries(productStatuses).map(([value, label]) => ({
              value,
              label,
            })),
          ]}
        />
        <Select
          label="Видимость в магазине"
          value={visibility}
          onChange={setVisibility}
          options={[
            { value: "all", label: "Все товары" },
            { value: "visible", label: "В магазине" },
            { value: "hidden", label: "Скрыты" },
          ]}
        />
        <Select
          label="Категория магазина"
          value={category}
          onChange={setCategory}
          options={[
            { value: "all", label: "Все категории" },
            ...categoryOptions,
          ]}
        />
      </div>
      {query.error && <Failure error={query.error} />}
      {batch.error && !publishAll && !categoryPicker && (
        <Failure error={batch.error} />
      )}
      {selected.length > 0 && writable && (
        <div className="site-actions">
          <span>Выбрано {selected.length}</span>
          <Button
            disabled={selected.some((row) => row.status === "archived")}
            busy={batch.isPending}
            onClick={() => mutate("publish", selected)}
          >
            Опубликовать
          </Button>
          <Button
            busy={batch.isPending}
            onClick={() => mutate("hide", selected)}
          >
            Скрыть
          </Button>
          <Button
            onClick={() => {
              batch.reset();
              setAssignCategory("");
              setCategoryPicker(true);
            }}
          >
            Назначить категорию
          </Button>
        </div>
      )}
      {!query.data && !query.error && <p role="status">Загружаем товары…</p>}
      {query.data && !filtered.length && (
        <p className="muted">По этим фильтрам товаров нет.</p>
      )}
      {writable && filtered.length > 0 && (
        <Checkbox
          label="Выбрать все отфильтрованные товары"
          showLabel
          checked={filtered.every((row) => selection.includes(row.id))}
          onChange={(checked) =>
            setSelection((ids) =>
              checked
                ? [...new Set([...ids, ...filtered.map((row) => row.id)])]
                : ids.filter((id) => !filtered.some((row) => row.id === id)),
            )
          }
        />
      )}
      {!!filtered.length && (
        <Table
          wide
          label="Карточки товаров"
          headings={[
            ...(writable ? ["Выбор"] : []),
            "Товар",
            "Статус",
            "Категории магазина",
            "Показывать в магазине",
            "Порядок",
            "Площадки",
          ]}
        >
          {filtered.map((row) => (
            <tr key={row.id}>
              {writable && (
                <td>
                  <Checkbox
                    label={`Выбрать ${row.name}`}
                    checked={selection.includes(row.id)}
                    onChange={(checked) =>
                      setSelection((ids) =>
                        checked
                          ? [...ids, row.id]
                          : ids.filter((id) => id !== row.id),
                      )
                    }
                  />
                </td>
              )}
              <th scope="row">
                <div className="site-product-name">
                  {row.photo_url && (
                    <img src={row.photo_url} alt="" loading="lazy" />
                  )}
                  <div>
                    <Button
                      size="compact"
                      variant="ghost"
                      onClick={() => setOpen(row.id)}
                    >
                      {row.name}
                    </Button>
                    <span className="muted">{row.code}</span>
                  </div>
                </div>
              </th>
              <td>{productStatuses[row.status] ?? row.status}</td>
              <td>
                {categories
                  .filter((item) => row.category_ids?.includes(item.id))
                  .map(({ name }) => name)
                  .join(", ") || "—"}
              </td>
              <td>
                {row.status === "archived"
                  ? "Архив · скрыт"
                  : row.published
                    ? "Да"
                    : "Нет"}
              </td>
              <td>{row.sort ?? 0}</td>
              <td>
                {row.providers.map((p) => providers[p]).join(", ") ||
                  "Нет карточек"}
              </td>
            </tr>
          ))}
        </Table>
      )}
      {open && (
        <ProductEditor
          id={open}
          categories={categories}
          writable={writable}
          canTag={canTag}
          close={() => setOpen(null)}
        />
      )}
      {publishAll && (
        <Dialog
          open
          onOpenChange={(v) => !v && setPublishAll(false)}
          title="Опубликовать активные товары"
          description={`В магазине появятся ${eligible.length} товаров, связанных с карточками площадок.`}
        >
          <div className="stack">
            <ul className="site-list">
              {eligible.map((row) => (
                <li key={row.id}>
                  {row.code} · {row.name}
                </li>
              ))}
            </ul>
            {batch.error && <Failure error={batch.error} />}
            <Button
              variant="primary"
              busy={batch.isPending}
              onClick={() => mutate("publish", eligible)}
            >
              Опубликовать этот список
            </Button>
          </div>
        </Dialog>
      )}
      {categoryPicker && (
        <Dialog
          open
          onOpenChange={(v) => !v && setCategoryPicker(false)}
          title="Назначить категорию"
          description={`Категория будет добавлена к ${selected.length} товарам.`}
        >
          <div className="stack">
            <Select
              label="Категория для выбранных товаров"
              options={categoryOptions}
              value={assignCategory}
              onChange={setAssignCategory}
            />
            {batch.error && <Failure error={batch.error} />}
            <Button
              variant="primary"
              busy={batch.isPending}
              disabled={!assignCategory}
              onClick={() => mutate("category", selected, assignCategory)}
            >
              Назначить
            </Button>
          </div>
        </Dialog>
      )}
    </Card>
  );
}

function ProductEditor({
  id,
  categories,
  writable,
  canTag,
  close,
}: {
  id: string;
  categories: SiteCategory[];
  writable: boolean;
  canTag: boolean;
  close: () => void;
}) {
  const query = useQuery({
    queryKey: [...keys, "product", id],
    queryFn: () =>
      result(
        api.GET("/v3/settings/site/products/{identity}", {
          params: { path: { identity: id } },
        }),
      ),
  });
  return (
    <Dialog
      open
      onOpenChange={(v) => !v && close()}
      title={query.data?.row.name ?? "Карточка товара"}
      description="Настройки карточки и предпросмотр опубликованных полей."
    >
      {query.error && <Failure error={query.error} />}
      {query.isPending && <p role="status">Загружаем карточку…</p>}
      {query.data && (
        <ProductForm
          key={query.data.row.version}
          detail={query.data}
          categories={categories}
          writable={writable}
          canTag={canTag}
        />
      )}
    </Dialog>
  );
}

function ProductForm({
  detail,
  categories,
  writable,
  canTag,
}: {
  detail: Detail;
  categories: SiteCategory[];
  writable: boolean;
  canTag: boolean;
}) {
  const client = useQueryClient();
  const row = detail.row;
  const [draft, setDraft] = useState<SiteProductInput>(() => ({
    version: row.version,
    slug: row.slug,
    title: row.title,
    subtitle: row.subtitle,
    description: row.description,
    photos: row.photos,
    main_cards: row.main_cards,
    sort: row.sort,
    published: row.published,
    category_ids: row.category_ids,
  }));
  const save = useMutation({
    mutationFn: () =>
      result(
        api.PUT("/v3/settings/site/products/{identity}", {
          params: { path: { identity: row.id } },
          body: draft,
        }),
      ),
    onSuccess: async (value) => {
      client.setQueryData([...keys, "product", row.id], value);
      await client.invalidateQueries({ queryKey: keys });
      toast.success("Карточка для магазина сохранена");
    },
  });
  const edit = (change: Partial<SiteProductInput>) =>
    setDraft((value) => ({ ...value, ...change }));
  const photos = draft.photos ?? [];
  function move(index: number, shift: number) {
    const next = [...photos];
    [next[index], next[index + shift]] = [next[index + shift], next[index]];
    edit({ photos: next });
  }
  const preview = detail.preview;
  return (
    <div className="stack site-product-editor">
      <form
        className="stack"
        onSubmit={(e) => {
          e.preventDefault();
          save.mutate();
        }}
      >
        {row.status === "archived" && (
          <p className="muted">Архивный товар скрыт в магазине.</p>
        )}
        <label className="site-check">
          <Checkbox
            label="Показывать в магазине"
            checked={!!draft.published}
            disabled={
              !writable || (row.status === "archived" && !draft.published)
            }
            onChange={(published) => edit({ published })}
          />
          Показывать в магазине
        </label>
        <Input
          label="Адрес товара"
          hint="Короткий адрес латиницей, например oat-bar. Если изменить адрес опубликованного товара, обновите ссылки на него."
          placeholder={row.code}
          readOnly={!writable}
          value={draft.slug ?? ""}
          onChange={(e) => edit({ slug: e.target.value.trim() || null })}
        />
        <Input
          label="Название для магазина"
          placeholder={row.name}
          maxLength={300}
          readOnly={!writable}
          value={draft.title ?? ""}
          onChange={(e) => edit({ title: e.target.value || null })}
        />
        <Input
          label="Подзаголовок"
          maxLength={300}
          readOnly={!writable}
          value={draft.subtitle ?? ""}
          onChange={(e) => edit({ subtitle: e.target.value || null })}
        />
        <Textarea
          label="Описание для магазина"
          placeholder="Возьмём описание из Wildberries, затем из Ozon"
          rows={4}
          maxLength={12000}
          readOnly={!writable}
          value={draft.description ?? ""}
          onChange={(e) => edit({ description: e.target.value || null })}
        />
        <small className="muted">
          Источник сохранённого описания · {detail.description_source}
        </small>
        <Input
          label="Порядок в магазине"
          type="number"
          min={-10000}
          max={10000}
          readOnly={!writable}
          value={draft.sort ?? 0}
          onChange={(e) => edit({ sort: e.target.valueAsNumber || 0 })}
        />
        <fieldset className="site-fieldset">
          <legend>Категории магазина</legend>
          {categories.map((category) => (
            <label className="site-check" key={category.id}>
              <Checkbox
                label={category.name}
                checked={draft.category_ids?.includes(category.id) ?? false}
                disabled={!writable}
                onChange={(checked) =>
                  edit({
                    category_ids: checked
                      ? [...(draft.category_ids ?? []), category.id]
                      : draft.category_ids?.filter((id) => id !== category.id),
                  })
                }
              />
              {category.name}
              {category.hidden ? " (скрыта)" : ""}
            </label>
          ))}
        </fieldset>
        <fieldset className="site-fieldset">
          <legend>Главные карточки</legend>
          {Object.entries(providers).map(([provider, name]) => {
            const key = provider as keyof typeof providers;
            const options = detail.card_options[key] ?? [];
            const auto = options.find(
              (item) => item.id === detail.default_cards[key],
            );
            return (
              <Select
                key={key}
                label={name}
                disabled={!writable || !options.length}
                value={draft.main_cards?.[key] ?? "auto"}
                options={[
                  {
                    value: "auto",
                    label: auto ? `Авто · ${auto.external}` : "Нет карточек",
                  },
                  ...options.map((option) => ({
                    value: option.id,
                    label: `${option.external} · ${option.name}`,
                  })),
                ]}
                onChange={(value) => {
                  const cards = { ...draft.main_cards };
                  if (value === "auto") delete cards[key];
                  else cards[key] = value;
                  edit({ main_cards: cards });
                }}
              />
            );
          })}
        </fieldset>
        <fieldset className="site-fieldset">
          <legend>Фото для магазина</legend>
          {!photos.length && (
            <span className="muted">Автоматически из главной карточки.</span>
          )}
          {photos.map((url, index) => (
            <div className="site-photo-row" key={url}>
              <img src={url} alt={`Фото ${index + 1}`} loading="lazy" />
              {writable && (
                <div className="site-actions">
                  <Button
                    type="button"
                    size="compact"
                    disabled={index === 0}
                    onClick={() => move(index, -1)}
                  >
                    Выше
                  </Button>
                  <Button
                    type="button"
                    size="compact"
                    disabled={index + 1 === photos.length}
                    onClick={() => move(index, 1)}
                  >
                    Ниже
                  </Button>
                  <Button
                    type="button"
                    size="compact"
                    onClick={() =>
                      edit({ photos: photos.filter((photo) => photo !== url) })
                    }
                  >
                    Убрать
                  </Button>
                </div>
              )}
            </div>
          ))}
          {writable && (
            <div className="site-photo-options">
              {detail.photo_options
                .filter((url) => !photos.includes(url))
                .map((url, index) => (
                  <Button
                    type="button"
                    key={url}
                    aria-label={`Добавить фото ${index + 1}`}
                    disabled={photos.length >= 30}
                    onClick={() => edit({ photos: [...photos, url] })}
                  >
                    <img src={url} alt="" loading="lazy" />
                  </Button>
                ))}
            </div>
          )}
        </fieldset>
        {save.error && <Failure error={save.error} />}
        {writable && (
          <Button variant="primary" type="submit" busy={save.isPending}>
            Сохранить карточку
          </Button>
        )}
      </form>
      <div className="site-actions">
        <span>
          Метки · {row.tags.map((tag) => tag.name).join(", ") || "нет меток"}
        </span>
        {writable && canTag && <TagAssignment ids={[row.id]} />}
      </div>
      <section className="site-preview stack" aria-label="Предпросмотр товара">
        <strong>Предпросмотр сохранённой карточки</strong>
        {preview.photos[0] && (
          <img src={preview.photos[0].url} alt="" loading="lazy" />
        )}
        <h3>{preview.title}</h3>
        {preview.subtitle && <p>{preview.subtitle}</p>}
        <p>{preview.description || "Нет данных об описании."}</p>
        {preview.composition && <p>Состав · {preview.composition}</p>}
        {preview.prices?.map((price) => (
          <p key={price.provider}>
            {providers[price.provider]} · {money(price.price)}
          </p>
        ))}
        <details>
          <summary>JSON ответа</summary>
          <pre>
            {JSON.stringify(
              { data: preview, meta: detail.preview_meta },
              null,
              2,
            )}
          </pre>
        </details>
      </section>
    </div>
  );
}
