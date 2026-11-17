import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { components } from "../../api/schema";
import { api } from "../../api/client";
import { SidePanel } from "../../ui/SidePanel";
import { NavIcon } from "../../ui/NavIcon";
import { Button, Checkbox, Select } from "../../ui/primitives";
import TaskInspector from "../tasks/TaskInspector";
import { useDrillDown } from "../../experience/Navigation";
import { useScreenActive, useScreenAddress } from "../../experience/address";
import { list, number, record, response, text } from "./model";
import { Failure, financeKey, State, Value } from "./shared";
import CategoryCreate from "./CategoryCreate";
import { n8 as t } from "./n8-copy";
import {
  articleKey,
  unknownArticles,
  type RuleInput,
  type UnknownArticle,
} from "./n8-model";
import "./n8.css";
import ArticleAI from "../ai/ArticleAI";
import { ai } from "../ai/copy";
type Dictionary = components["schemas"]["FinanceDictionary"];
type Plan = { body: RuleInput; data: Record<string, unknown> };
export default function NewArticles({
  dictionary,
  writable,
}: {
  dictionary: Dictionary;
  writable: boolean;
}) {
  const address = useScreenAddress(),
    active = useScreenActive();
  const [open, setOpen] = useState(
    () =>
      new URL(address, location.origin).searchParams.get("new_articles") ===
      "1",
  );
  useEffect(() => {
    if (
      active &&
      new URL(address, location.origin).searchParams.get("new_articles") === "1"
    )
      setOpen(true);
  }, [address, active]);
  const [checked, setChecked] = useState<string[]>([]);
  const [chosen, setChosen] = useState<UnknownArticle[] | null>(null);
  const [task, setTask] = useState<string>();
  const drill = useDrillDown();
  const query = useQuery({
    queryKey: [...financeKey, "unknown-articles"],
    queryFn: () => response(api.GET("/v3/finance/rules/unknown")),
  });
  const sources = useQuery({
    queryKey: [...financeKey, "sources"],
    queryFn: () => response(api.GET("/v3/finance/sources")),
  });
  const items = unknownArticles(query.data?.items);
  const selected = items.filter(
    (item) =>
      checked.includes(articleKey(item)) && !!item.suggestion.category_code,
  );
  return (
    <>
      <details
        className="n8-new-articles"
        open={open}
        onToggle={(event) => setOpen(event.currentTarget.open)}
      >
        <summary>
          {query.data ? t.unknown(items.length) : t.unknownTitle}
        </summary>
        <div className="stack n8-list">
          {writable && !!items.length && <ArticleAI />}
          <State query={query} />
          {query.data && !items.length && <p className="muted">{t.matched}</p>}
          {writable && items.some((item) => item.suggestion.category_code) && (
            <Button
              disabled={!selected.length}
              onClick={() => setChosen(selected)}
            >
              {t.acceptMany} · {selected.length}
            </Button>
          )}
          {items.map((item) => {
            const key = articleKey(item),
              suggestion = item.suggestion;
            const source = list(sources.data?.items).find(
              (source) => source.id === item.source_id,
            );
            return (
              <article className="n8-unknown" key={key}>
                {writable && !!suggestion.category_code && (
                  <Checkbox
                    label={t.select(item.display)}
                    checked={checked.includes(key)}
                    onChange={(value) =>
                      setChecked((old) =>
                        value ? [...old, key] : old.filter((id) => id !== key),
                      )
                    }
                  />
                )}
                <div className="stack n8-unknown-main">
                  <strong>{item.display}</strong>
                  <span className="small muted">
                    {text(
                      source?.name,
                      text(source?.label, item.source_id || t.source),
                    )}{" "}
                    · {t.rows(item.count)} · <Value value={item.amount} />
                  </span>
                  <span className="small" title={text(suggestion.why, "")}>
                    {suggestion.source === "ai" && <span title={ai.article}>{ai.badge} · </span>}
                    {suggestion.category_code
                      ? t.suggested(
                          text(suggestion.name),
                          new Intl.NumberFormat("ru-RU", {
                            style: "percent",
                          }).format(number(suggestion.confidence) ?? 0),
                        )
                      : t.noSuggestion}
                  </span>
                  <div className="n8-actions">
                    {writable && (
                      <>
                        {!!suggestion.category_code && (
                          <Button onClick={() => setChosen([item])}>
                            {t.accept}
                          </Button>
                        )}
                        <Button
                          variant="ghost"
                          onClick={() =>
                            setChosen([{ ...item, suggestion: {} }])
                          }
                        >
                          {t.choose}
                        </Button>
                      </>
                    )}
                    {item.task_id && (
                      <Button
                        variant="ghost"
                        onClick={() => setTask(item.task_id)}
                      >
                        {t.task}
                      </Button>
                    )}
                  </div>
                </div>
              </article>
            );
          })}
        </div>
      </details>
      <SidePanel
        open={!!chosen && writable}
        close={() => setChosen(null)}
        title={t.mapping}
        description={t.mappingHint}
        icon={<NavIcon id="finance" />}
      >
        {chosen && (
          <Mapping
            key={chosen.map(articleKey).join(":")}
            items={chosen}
            dictionary={dictionary}
            done={() => {
              setChosen(null);
              setChecked([]);
            }}
          />
        )}
      </SidePanel>
      <TaskInspector
        id={task}
        title={t.task}
        close={() => setTask(undefined)}
        select={(item) => drill(`/tasks/${item.id}`)}
      />
    </>
  );
}
function Mapping({
  items,
  dictionary,
  done,
}: {
  items: UnknownArticle[];
  dictionary: Dictionary;
  done: () => void;
}) {
  const client = useQueryClient();
  const [categories, setCategories] = useState(() =>
    items.map((item) => text(item.suggestion.category_code, "")),
  );
  const [saved, setSaved] = useState<string[]>([]);
  const preview = useMutation({
    mutationFn: async () => {
      const plans: Plan[] = [];
      for (const [i, item] of items.entries()) {
        if (saved.includes(articleKey(item))) continue;
        const category = dictionary.categories.find(
          (category) => category.code === categories[i],
        );
        if (!category) throw new Error(t.noSuggestion);
        const body: RuleInput = {
          label: item.label,
          direction: item.direction,
          source_id: item.source_id,
          version: item.version,
          category_code: category.code,
          kind: category.kind as RuleInput["kind"],
          applies_to: "all",
        };
        const data = await response(
          api.POST("/v3/finance/rules/preview", { body }),
        );
        plans.push({ body, data });
      }
      return plans;
    },
  });
  const save = useMutation({
    mutationFn: async () => {
      for (const plan of preview.data ?? []) {
        await response(
          api.PUT("/v3/finance/rules", {
            body: {
              ...plan.body,
              preview_hash: text(plan.data.preview_hash, ""),
            },
          }),
        );
        const item = items.find(
          (item) =>
            item.label === plan.body.label &&
            item.direction === plan.body.direction &&
            item.source_id === plan.body.source_id,
        )!;
        setSaved((old) => [...old, articleKey(item)]);
        await Promise.all([
          client.invalidateQueries({ queryKey: financeKey }),
          client.invalidateQueries({ queryKey: ["platform", "tasks"] }),
          client.invalidateQueries({ queryKey: ["platform", "myday"] }),
        ]);
      }
    },
    onSuccess: done,
    onError: () => preview.reset(),
  });
  const busy = preview.isPending || save.isPending;
  return (
    <div className="stack">
      <fieldset className="n8-fields stack" disabled={busy}>
        {items.map(
          (item, index) =>
            !saved.includes(articleKey(item)) && (
              <div className="stack" key={articleKey(item)}>
                <strong>{item.display}</strong>
                <Select
                  label={t.chooseLabel}
                  value={categories[index]}
                  options={dictionary.categories
                    .filter(
                      (category) =>
                        category.direction === item.direction ||
                        category.direction === "both" ||
                        (item.direction === "in" &&
                          [
                            "opex",
                            "salary",
                            "financial_expense",
                            "tax",
                            "cogs_payment",
                          ].includes(category.kind)),
                    )
                    .map((category) => ({
                      value: category.code,
                      label: category.name,
                    }))}
                  onChange={(value) => {
                    setCategories((old) =>
                      old.map((category, i) =>
                        i === index ? value : category,
                      ),
                    );
                    preview.reset();
                    save.reset();
                  }}
                />
              </div>
            ),
        )}
        <CategoryCreate />
        <Button
          disabled={
            busy ||
            items.some(
              (item, i) => !saved.includes(articleKey(item)) && !categories[i],
            )
          }
          onClick={() => {
            save.reset();
            preview.mutate();
          }}
        >
          {t.preview}
        </Button>
      </fieldset>
      {!!saved.length && <p role="status">{t.savedRules(saved.length)}</p>}
      {preview.data?.map((plan) => (
        <div
          className="n8-preview stack"
          key={`${plan.body.source_id}:${plan.body.direction}:${plan.body.label}`}
        >
          <strong>
            {plan.body.label} →{" "}
            {
              dictionary.categories.find(
                (category) => category.code === plan.body.category_code,
              )?.name
            }
          </strong>
          <p>
            {t.previewText(
              number(plan.data.operations) ?? 0,
              number(plan.data.monthly_plans) ?? 0,
            )}{" "}
            <Value value={record(plan.data.amounts).combined} />
          </p>
          <p className="muted">
            {t.protected(number(plan.data.protected_count) ?? 0)}
          </p>
        </div>
      ))}
      {!!preview.data?.length && (
        <Button variant="primary" disabled={busy} onClick={() => save.mutate()}>
          {preview.data.length === 1 ? t.saveRule : t.saveRules}
        </Button>
      )}
      <Failure error={preview.error || save.error} />
    </div>
  );
}
