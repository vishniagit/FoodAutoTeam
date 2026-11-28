import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import type { components } from "../../api/schema";
import { result } from "../../shell/model";
import { State } from "../../ui/Operations";
import { Button, Input, Select, Toolbar } from "../../ui/primitives";
import { identifiers, queryKey } from "./model";
import { t } from "./copy";

export type Trigger = components["schemas"]["ReplyTrigger"];
export type TriggerRow = Trigger & { key: string };

const kinds = [
  { value: "any", label: "Отзыв или вопрос" },
  { value: "review", label: "Отзыв" },
  { value: "question", label: "Вопрос" },
];
const media = [
  { value: "any", label: "Любые" },
  { value: "photo", label: "Есть фото" },
  { value: "video", label: "Есть видео" },
  { value: "either", label: "Есть фото или видео" },
  { value: "none", label: "Нет фото и видео" },
];
const ratings = [{ value: "any", label: "Любая" }, ...[1, 2, 3, 4, 5].map((n) => ({ value: String(n), label: String(n) }))];

export function validTriggers(rows: TriggerRow[]) {
  return rows.every((row) => row.template_code && (row.min_rating ?? 1) <= (row.max_rating ?? 5));
}

export function moveTrigger(rows: TriggerRow[], index: number, offset: number) {
  const next = index + offset;
  if (next < 0 || next >= rows.length) return rows;
  const result = [...rows];
  [result[index], result[next]] = [result[next], result[index]];
  return result;
}

export function ReplyTriggers({ rows, onChange }: { rows: TriggerRow[]; onChange: (rows: TriggerRow[]) => void }) {
  const query = useQuery({
    queryKey: [...queryKey, "reply-templates"],
    queryFn: ({ signal }) => result(api.GET("/v3/feedback/templates", { signal })),
  });
  const options = query.data?.items.filter((item) => item.active).map((item) => ({ value: item.code, label: item.title })) ?? [];
  function update(key: string, change: Partial<Trigger>) {
    onChange(rows.map((row) => row.key === key ? { ...row, ...change } : row));
  }
  return (
    <div className="ms2-triggers stack">
      <p className="small muted">{t.triggerHint}</p>
      <State query={query} />
      {rows.map((row, index) => (
        <fieldset key={row.key} className="autopilot-scope ms2-trigger">
          <legend>{t.priority} {index + 1}</legend>
          <Select label={t.template} value={row.template_code} onChange={(template_code) => update(row.key, { template_code })}
            options={options.some((option) => option.value === row.template_code) || !row.template_code ? options
              : [...options, { value: row.template_code, label: t.unavailableTemplate }]} />
          <Select label={t.appealKind} value={row.kind ?? "any"} options={kinds}
            onChange={(value) => update(row.key, { kind: value as Trigger["kind"],
              ...(value === "question" ? { min_rating: null, max_rating: null } : {}) })} />
          {row.kind !== "question" && <div className="ms2-trigger-pair">
            <Select label={t.minRating} value={String(row.min_rating ?? "any")} options={ratings}
              onChange={(value) => update(row.key, { min_rating: value === "any" ? null : Number(value) })} />
            <Select label={t.maxRating} value={String(row.max_rating ?? "any")} options={ratings}
              onChange={(value) => update(row.key, { max_rating: value === "any" ? null : Number(value) })} />
          </div>}
          <Select label={t.media} value={row.media ?? "any"} options={media}
            onChange={(value) => update(row.key, { media: value as Trigger["media"] })} />
          <CommaInput label={t.words} initial={row.words} onChange={(words) => update(row.key, { words })} />
          <CommaInput label={t.stopWords} initial={row.stop_words} onChange={(stop_words) => update(row.key, { stop_words })} />
          <div className="ms2-trigger-pair">
            <Input label={t.brand} value={row.brand ?? ""} maxLength={120} onChange={(event) => update(row.key, { brand: event.target.value })} />
            <Input label={t.category} hint="Оставьте поле пустым, если триггер подходит для всех категорий в области правила." value={row.category ?? ""} maxLength={120} onChange={(event) => update(row.key, { category: event.target.value })} />
          </div>
          <CommaInput label={t.triggerSku} initial={row.sku_ids} onChange={(sku_ids) => update(row.key, { sku_ids })} />
          <Toolbar>
            <Button type="button" disabled={index === 0} onClick={() => onChange(moveTrigger(rows, index, -1))}>{t.higher}</Button>
            <Button type="button" disabled={index + 1 === rows.length} onClick={() => onChange(moveTrigger(rows, index, 1))}>{t.lower}</Button>
            <Button type="button" variant="ghost" onClick={() => onChange(rows.filter((item) => item.key !== row.key))}>{t.removeTrigger}</Button>
          </Toolbar>
        </fieldset>
      ))}
      <Button type="button" disabled={rows.length >= 25 || !options.length}
        onClick={() => onChange([...rows, { key: crypto.randomUUID(), template_code: options[0].value, kind: "any", media: "any", brand: "", category: "" }])}>{t.addTrigger}</Button>
    </div>
  );
}

function CommaInput({ label, initial, onChange }: { label: string; initial?: string[]; onChange: (values: string[]) => void }) {
  return <Input label={label} defaultValue={initial?.join(", ")} onChange={(event) => onChange(identifiers(event.target.value))} />;
}
