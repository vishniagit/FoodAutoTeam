import { x7 } from "../sections/finance/x7-copy";
import QuickExpense from "../sections/finance/QuickExpense";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api } from "../api/client";
import type { components } from "../api/schema";
import { result, type SearchItem } from "./model";
import { Button, Input, Select } from "../ui/primitives";
import PeriodPicker from "../ui/PeriodPicker";
import { Failure, State, rows, text, record } from "../ui/Operations";
import { t } from "../sections/settings/p18-copy";
import "../sections/settings/p18.css";
export type QuickKind = "product" | "idea" | "expense";
export const quickTitles = {
  product: t.quickProduct,
  idea: t.quickIdea,
  expense: x7.newExpense,
};

export default function QuickCreate(props: {kind: QuickKind; done: () => void; select: (item: SearchItem) => void; go: (path: string) => void}) {
  return props.kind === "expense" ? <QuickExpense/> : <ExistingQuickCreate {...props}/>;
}
function ExistingQuickCreate({
  kind,
  done,
  select,
  go,
}: {
  kind: QuickKind;
  done: () => void;
  select: (item: SearchItem) => void;
  go: (path: string) => void;
}) {
  const client = useQueryClient();
  const [id] = useState(() => crypto.randomUUID());
  const [name, setName] = useState(""),
    [code, setCode] = useState(""),
    [category, setCategory] = useState(""),
    [brand, setBrand] = useState("");
  const [price, setPrice] = useState(""),
    [cost, setCost] = useState(""),
    [concept, setConcept] = useState("");
  const today = new Date().toISOString().slice(0, 10);
  const [paidOn, setPaidOn] = useState(today),
    [period, setPeriod] = useState(today.slice(0, 7)),
    [amount, setAmount] = useState(""),
    [account, setAccount] = useState(""),
    [counterparty, setCounterparty] = useState(""),
    [note, setNote] = useState("");
  const options = useQuery({
    queryKey: ["platform", "quick-expense-options"],
    queryFn: () => result(api.GET("/v3/quick-create/expense-options")),
    enabled: kind === "expense",
  });
  const mutation = useMutation({
    mutationFn: async () => {
      if (kind === "product")
        return result(
          api.POST("/v3/quick-create/product", {
            body: {
              name,
              code,
              category,
              brand,
              price,
              cost,
              channels: [],
              stock: 0,
            },
          }),
        );
      if (kind === "idea")
        return result(
          api.POST("/v3/new-products/ideas", {
            body: {
              request_id: id,
              title: name,
              concept,
              price,
              cost,
              fees_pct: "30",
              min_margin_pct: "20",
            },
          }),
        );
      const selected = rows(options.data?.categories).find(
        (v) => v.code === category,
      );
      return result(
        api.POST("/v3/quick-create/expense", {
          body: {
            id,
            paid_on: paidOn,
            period: `${period}-01`,
            amount,
            account,
            direction: "out",
            kind: text(
              selected?.kind,
              "opex",
            ) as components["schemas"]["Operation"]["kind"],
            category_code: category,
            counterparty,
            note,
            planned: false,
          },
        }),
      );
    },
    onSuccess: async (value) => {
      await Promise.all([
        client.invalidateQueries({ queryKey: ["platform", "products"] }),
        client.invalidateQueries({ queryKey: ["platform", "search"] }),
        client.invalidateQueries({ queryKey: ["platform", "new-products"] }),
        client.invalidateQueries({ queryKey: ["platform", "finance"] }),
      ]);
      toast.success(t.created);
      done();
      if (kind === "product")
        select({ kind: "product", id: text(record(value).id), title: name });
      else if (kind === "idea") {
        go("/new-products");
      } else go("/finance");
    },
  });
  return (
    <form
      className="p18-form"
      onSubmit={(e) => {
        e.preventDefault();
        mutation.mutate();
      }}
    >
      {kind === "expense" ? (
        <>
          <State query={options} />
          <PeriodPicker
            mode="date"
            label={t.paidOn}
            value={paidOn}
            onChange={setPaidOn}
            required
          />
          <PeriodPicker
            mode="period"
            label={t.accountingPeriod}
            value={period}
            onChange={setPeriod}
            required
          />
          <Input
            label={t.amount}
            type="number"
            value={amount}
            min="0.01"
            step="0.01"
            onChange={(e) => setAmount(e.target.value)}
            required
          />
          <Select
            label={t.account}
            value={account}
            onChange={setAccount}
            options={rows(options.data?.accounts).map((v) => ({
              value: text(v.code),
              label: text(v.name),
            }))}
          />
          <Select
            label={t.category}
            value={category}
            onChange={setCategory}
            options={rows(options.data?.categories)
              .filter(
                (v) =>
                  v.kind !== "salary" &&
                  ["out", "both"].includes(text(v.direction)),
              )
              .map((v) => ({ value: text(v.code), label: text(v.name) }))}
          />
          <Input
            label={t.counterparty}
            value={counterparty}
            onChange={(e) => setCounterparty(e.target.value)}
            maxLength={300}
          />
          <Input
            label={t.note}
            value={note}
            onChange={(e) => setNote(e.target.value)}
            maxLength={500}
          />
        </>
      ) : (
        <>
          <Input
            label={t.name}
            value={name}
            onChange={(e) => setName(e.target.value)}
            required
            minLength={3}
            maxLength={200}
          />
          {kind === "product" ? (
            <>
              <Input
                label={t.code}
                value={code}
                onChange={(e) => setCode(e.target.value)}
                required
                minLength={2}
                maxLength={64}
              />
              <Input
                label={t.category}
                value={category}
                onChange={(e) => setCategory(e.target.value)}
                required
                minLength={2}
                maxLength={100}
              />
              <Input
                label={t.brand}
                value={brand}
                onChange={(e) => setBrand(e.target.value)}
                maxLength={120}
              />
            </>
          ) : (
            <label>
              {t.concept}
              <textarea
                value={concept}
                onChange={(e) => setConcept(e.target.value)}
                required
                minLength={3}
                maxLength={4000}
              />
            </label>
          )}
          <Input
            label={t.price}
            type="number"
            min="0.01"
            step="0.01"
            value={price}
            onChange={(e) => setPrice(e.target.value)}
            required
          />
          <Input
            label={t.cost}
            type="number"
            min="0"
            step="0.01"
            value={cost}
            onChange={(e) => setCost(e.target.value)}
            required
          />
        </>
      )}
      <Failure error={mutation.error} />
      <Button
        type="submit"
        variant="primary"
        disabled={
          mutation.isPending || (kind === "expense" && (!account || !category))
        }
      >
        {t.create}
      </Button>
    </form>
  );
}
