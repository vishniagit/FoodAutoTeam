import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../../../api/client";
import { ak3 as t } from "../../../i18n/ak3";
import { date } from "../../../lib/format";
import { Input, Select, Textarea } from "../../../ui/primitives";
import { result } from "../request";
import { committeeKey, ticket } from "./model";
import { Load, useCommitteeMutation } from "./shared";
import { type Plan, type Budget, type Article, displayMoney, params } from "./Launch";
import { Editor, orderOptions } from "./LaunchBudget";

export function ExpenseEditor({
  plan,
  budget,
  close,
}: {
  plan: Plan;
  budget: Budget;
  close: () => void;
}) {
  const [article, setArticle] = useState<Article>("samples");
  const [source, setSource] = useState("");
  const [search, setSearch] = useState("");
  const sources = useQuery({
    queryKey: [...committeeKey, "launch-expenses", plan.id, search],
    queryFn: ({ signal }) =>
      result(
        api.GET(
          "/v3/assortment-committee/launches/{identity}/expense-options",
          {
            params: { ...params(plan.id), query: { q: search } },
            signal,
          },
        ),
      ),
  });
  const [order, setOrder] = useState("");
  const save = useCommitteeMutation(
    () =>
      result(
        api.POST("/v3/assortment-committee/launches/{identity}/expenses", {
          params: params(plan.id),
          body: {
            ...ticket(plan.version),
            article,
            source_id: source.trim(),
            order_id: ["batch", "samples"].includes(article) ? order || null : null,
          },
        }),
      ),
    close,
  );
  return (
    <Editor
      title={t.linkExpense}
      close={close}
      mutation={{
        ...save,
        mutate: () => {
          if (source) save.mutate();
        },
      }}
    >
      <Select
        label={t.article}
        value={article}
        onChange={(value) => setArticle(value as Article)}
        options={budget.lines.map((line) => ({
          value: line.article,
          label: line.label,
        }))}
      />
      <Input
        label="Поиск операции"
        value={search}
        maxLength={120}
        onChange={(event) => setSearch(event.target.value)}
      />
      <Load
        pending={sources.isPending}
        error={sources.error}
        retry={sources.refetch}
      />
      {sources.data?.length ? (
        <Select
          label="Операция из журнала денег"
          value={source}
          onChange={setSource}
          options={sources.data.map((row) => ({
            value: row.id,
            label: `${date(row.day)} · ${displayMoney(row.amount)} · ${row.label}`,
          }))}
        />
      ) : (
        sources.data && <p>Нет данных · подходящие операции не найдены.</p>
      )}
      {budget.orders.some((item) => item.article === article) && (
        <Select
          label={t.order}
          value={order}
          onChange={setOrder}
          options={orderOptions(budget.orders)}
        />
      )}
    </Editor>
  );
}

export function OverageEditor({
  plan,
  budget,
  close,
}: {
  plan: Plan;
  budget: Budget;
  close: () => void;
}) {
  const [order, setOrder] = useState(
    budget.draft_orders.length === 1 ? budget.draft_orders[0].id : "",
  );
  const [reason, setReason] = useState("");
  const save = useCommitteeMutation(
    () =>
      result(
        api.POST("/v3/assortment-committee/launches/{identity}/overage", {
          params: params(plan.id),
          body: { ...ticket(plan.version), reason, order_id: order || null },
        }),
      ),
    close,
  );
  return (
    <Editor title={t.excess} close={close} mutation={save} action={t.request}>
      {budget.draft_orders.length > 0 && (
        <Select
          label={t.order}
          value={order}
          onChange={setOrder}
          options={orderOptions(budget.draft_orders)}
        />
      )}
      <Textarea
        label={t.overageReason}
        required
        maxLength={2000}
        value={reason}
        onChange={(event) => setReason(event.target.value)}
      />
    </Editor>
  );
}
