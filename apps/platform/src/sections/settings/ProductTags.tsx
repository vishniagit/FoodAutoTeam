import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { toast } from "sonner";
import { api } from "../../api/client";
import { result } from "../../shell/model";
import { Failure, Table } from "../../ui/Operations";
import { Dialog } from "../../ui/overlays";
import {
  Badge,
  Button,
  Card,
  Checkbox,
  Input,
  Select,
} from "../../ui/primitives";
import { keys, tagKey, type Tag, type TagInput } from "./site-model";

import "./site.css";

const colors = {
  neutral: "Серый",
  accent: "Акцент",
  success: "Зелёный",
  warning: "Жёлтый",
  danger: "Красный",
  info: "Синий",
} as const;
const tone = (color: Tag["color"]) => (color === "accent" ? "info" : color);
export const useProductTags = () =>
  useQuery({
    queryKey: tagKey,
    queryFn: () => result(api.GET("/v3/settings/product-tags")),
  });

export function ProductTags({ writable }: { writable: boolean }) {
  const query = useProductTags();
  const [editor, setEditor] = useState<Tag | "new" | null>(null);
  return (
    <Card
      title="Метки товаров"
      aside={
        writable && (
          <Button onClick={() => setEditor("new")}>Добавить метку</Button>
        )
      }
    >
      {query.error && <Failure error={query.error} />}
      {query.data?.length === 0 && <p className="muted">Меток пока нет.</p>}
      {!!query.data?.length && (
        <Table
          label="Справочник меток товаров"
          headings={[
            "Метка",
            "Адрес",
            "В магазине",
            "В справочнике",
            "Порядок",
            ...(writable ? ["Действия"] : []),
          ]}
        >
          {query.data.map((tag) => (
            <tr key={tag.id}>
              <th scope="row">
                <span
                  className={
                    tag.color === "accent" ? "site-accent-tag" : undefined
                  }
                >
                  <Badge tone={tone(tag.color)}>{tag.name}</Badge>
                </span>
              </th>
              <td>{tag.slug}</td>
              <td>{tag.on_site ? "Да" : "Нет"}</td>
              <td>{tag.hidden ? "Скрыта" : "Видна"}</td>
              <td>{tag.sort}</td>
              {writable && (
                <td>
                  <Button size="compact" onClick={() => setEditor(tag)}>
                    Изменить
                  </Button>
                </td>
              )}
            </tr>
          ))}
        </Table>
      )}
      {editor && (
        <TagEditor
          tag={editor === "new" ? undefined : editor}
          close={() => setEditor(null)}
        />
      )}
    </Card>
  );
}

function TagEditor({ tag, close }: { tag?: Tag; close: () => void }) {
  const client = useQueryClient();
  const [draft, setDraft] = useState<TagInput>(() =>
    tag
      ? {
          name: tag.name,
          slug: tag.slug,
          color: tag.color,
          on_site: tag.on_site,
          hidden: tag.hidden,
          sort: tag.sort,
          version: tag.version,
        }
      : {
          name: "",
          slug: "",
          color: "neutral",
          on_site: false,
          hidden: false,
          sort: 0,
          version: 0,
        },
  );
  const save = useMutation({
    mutationFn: () =>
      tag
        ? result(
            api.PUT("/v3/settings/product-tags/{identity}", {
              params: { path: { identity: tag.id } },
              body: draft,
            }),
          )
        : result(api.POST("/v3/settings/product-tags", { body: draft })),
    onSuccess: async () => {
      await Promise.all([
        client.invalidateQueries({ queryKey: tagKey }),
        client.invalidateQueries({ queryKey: keys }),
        client.invalidateQueries({ queryKey: ["platform", "products"] }),
      ]);
      close();
    },
  });
  return (
    <Dialog
      open
      onOpenChange={(v) => !v && close()}
      title={tag ? "Изменить метку" : "Добавить метку"}
      description="Метки помогают фильтровать товары и могут отображаться в магазине."
    >
      <form
        className="stack"
        onSubmit={(e) => {
          e.preventDefault();
          save.mutate();
        }}
      >
        <Input
          label="Название метки"
          required
          maxLength={120}
          value={draft.name}
          onChange={(e) => setDraft({ ...draft, name: e.target.value })}
        />
        <Input
          label="Адрес метки"
          required
          pattern="[a-z0-9]+(?:-[a-z0-9]+)*"
          maxLength={160}
          value={draft.slug}
          onChange={(e) => setDraft({ ...draft, slug: e.target.value })}
        />
        <Select
          label="Цвет"
          value={draft.color}
          onChange={(value) =>
            setDraft({ ...draft, color: value as Tag["color"] })
          }
          options={Object.entries(colors).map(([value, label]) => ({
            value,
            label,
          }))}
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
            label="Показывать в магазине"
            checked={draft.on_site}
            onChange={(on_site) => setDraft({ ...draft, on_site })}
          />
          Показывать в магазине
        </label>
        <label className="site-check">
          <Checkbox
            label="Скрыть метку"
            checked={draft.hidden}
            onChange={(hidden) => setDraft({ ...draft, hidden })}
          />
          Скрыть метку
        </label>
        {save.error && <Failure error={save.error} />}
        <Button variant="primary" type="submit" busy={save.isPending}>
          Сохранить метку
        </Button>
      </form>
    </Dialog>
  );
}

export function TagAssignment({
  ids,
  summary = false,
}: {
  ids: string[];
  summary?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const query = useQuery({
    queryKey: [...tagKey, "assign", ids],
    enabled: ids.length > 0 && (open || summary),
    queryFn: () =>
      result(
        api.GET("/v3/product-tags/assignments", { params: { query: { ids } } }),
      ),
  });
  return (
    <>
      {summary && !!query.data?.[0]?.tags.length && (
        <div className="site-actions">
          {query.data[0].tags.map((tag) => (
            <Badge key={tag.id} tone={tone(tag.color)}>
              {tag.name}
            </Badge>
          ))}
        </div>
      )}
      <Button
        size="compact"
        disabled={!ids.length}
        onClick={() => setOpen(true)}
      >
        {ids.length === 1 ? "Изменить метки" : "Назначить метки"}
      </Button>
      {open && (
        <Dialog
          open
          onOpenChange={(v) => !v && setOpen(false)}
          title={ids.length === 1 ? "Метки товара" : "Метки выбранных товаров"}
          description={
            ids.length === 1
              ? "Отметьте нужные метки."
              : `Выбрано товаров: ${ids.length}.`
          }
        >
          {query.error && <Failure error={query.error} />}
          {query.isPending && <p role="status">Загружаем метки…</p>}
          {query.data && (
            <AssignForm assignments={query.data} close={() => setOpen(false)} />
          )}
        </Dialog>
      )}
    </>
  );
}
type Assignment =
  import("../../api/schema").components["schemas"]["SiteSettingsTagAssignment"][];

function AssignForm({
  assignments,
  close,
}: {
  assignments: Assignment;
  close: () => void;
}) {
  const query = useProductTags();
  const client = useQueryClient();
  const single = assignments.length === 1;
  const [selected, setSelected] = useState(() =>
    single ? assignments[0].tags.map((tag) => tag.id) : [],
  );
  const [action, setAction] = useState<"add" | "remove">("add");
  const save = useMutation({
    mutationFn: () =>
      result(
        api.PUT("/v3/product-tags/assignments", {
          body: {
            action: single ? "replace" : action,
            tag_ids: selected,
            items: assignments.map(({ id, version }) => ({ id, version })),
          },
        }),
      ),
    onSuccess: async () => {
      await Promise.all([
        client.invalidateQueries({ queryKey: tagKey }),
        client.invalidateQueries({ queryKey: keys }),
        client.invalidateQueries({ queryKey: ["platform", "products"] }),
      ]);
      toast.success("Метки сохранены");
      close();
    },
  });
  return (
    <div className="stack">
      {!single && (
        <Select
          label="Действие с метками"
          value={action}
          options={[
            { value: "add", label: "Добавить" },
            { value: "remove", label: "Убрать" },
          ]}
          onChange={(value) => setAction(value === "remove" ? value : "add")}
        />
      )}
      <fieldset className="site-fieldset">
        <legend>Метки</legend>
        {query.data
          ?.filter(
            (tag) =>
              !tag.hidden || selected.includes(tag.id) || action === "remove",
          )
          .map((tag) => (
            <label className="site-check" key={tag.id}>
              <Checkbox
                label={tag.name}
                checked={selected.includes(tag.id)}
                onChange={(checked) =>
                  setSelected((ids) =>
                    checked
                      ? [...ids, tag.id]
                      : ids.filter((id) => id !== tag.id),
                  )
                }
              />
              {tag.name}
              {tag.hidden ? " (скрыта)" : ""}
            </label>
          ))}
      </fieldset>
      {query.data?.length === 0 && (
        <p className="muted">Создайте метки в справочнике.</p>
      )}
      {(query.error || save.error) && (
        <Failure error={query.error || save.error} />
      )}
      <Button
        variant="primary"
        busy={save.isPending}
        disabled={!query.data?.length || (!single && !selected.length)}
        onClick={() => save.mutate()}
      >
        Сохранить метки
      </Button>
    </div>
  );
}
