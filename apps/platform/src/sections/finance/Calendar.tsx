import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import type { Me } from "../../shell/model";
import { Button, Card, Input, Select, Toolbar } from "../../ui/primitives";
import PeriodPicker from "../../ui/PeriodPicker";
import { Dialog } from "../../ui/overlays";
import { date } from "../../lib/format";
import { f } from "./copy";
import { inputCopy as t } from "./inputCopy";
import {
  exactAmount,
  list,
  monthLabel,
  response,
  text,
  type Data,
} from "./model";
import {
  Failure,
  financeKey,
  NoData,
  State,
  Table,
  useWrite,
  Value,
} from "./shared";
import { ExportButton } from "./InputShared";
export default function Calendar({ months, me }: { months: string[]; me: Me }) {
  const [edit, setEdit] = useState<Data | null>(null);
  const [id, setId] = useState("");
  const [month, setMonth] = useState(months.at(-1)!);
  const [category, setCategory] = useState("");
  const [amount, setAmount] = useState("");
  const query = useQuery({
    queryKey: [...financeKey, "calendar", months],
    queryFn: () =>
      response(
        api.GET("/v3/finance/calendar", {
          params: { query: { months: months.join(",") } },
        }),
      ),
  });
  const dictionary = useQuery({
    queryKey: [...financeKey, "dictionary"],
    queryFn: () => response(api.GET("/v3/finance/dictionary")),
  });
  const save = useWrite(
    () =>
      response(
        api.PUT("/v3/finance/plans/{identity}", {
          params: { path: { identity: id } },
          body: {
            version: Number(edit?.version || 0),
            month,
            category_code: category,
            amount: exactAmount(amount)!,
          },
        }),
      ),
    () => setEdit(null),
  );
  const label = (kind: unknown) =>
    t.kinds[kind as keyof typeof t.kinds] || text(kind);
  const open = (row: Data) => {
    setEdit(row);
    setId(text(row.id, crypto.randomUUID()));
    setMonth(text(row.month, months.at(-1)!));
    setCategory(text(row.category_code, ""));
    setAmount(text(row.amount, ""));
  };
  return (
    <>
      <Toolbar>
        {me.permissions.includes("finance.write") && (
          <Button variant="primary" onClick={() => open({})}>
            {t.newPlan}
          </Button>
        )}
        <ExportButton body={{ kind: "calendar", months: months.join(",") }} />
      </Toolbar>
      <State query={query} />
      {query.data && (
        <>
          <Card title={t.calendar}>
            <p className="muted">{t.planHint}</p>
            {list(query.data.matrix).length ? (
              <Table
                caption={t.calendar}
                headings={[f.month, f.name, t.plan, t.actual]}
              >
                {list(query.data.matrix).map((r, i) => (
                  <tr key={i}>
                    <td>{monthLabel(text(r.month))}</td>
                    <td>{label(r.kind)}</td>
                    <td>
                      <Value value={r.plan} />
                    </td>
                    <td>
                      <Value value={r.actual} />
                    </td>
                  </tr>
                ))}
              </Table>
            ) : (
              <NoData />
            )}
          </Card>
          <Card title={t.plan}>
            {list(query.data.items).length === 0 && <NoData />}
            {list(query.data.items).map((r) => (
              <div key={text(r.id)} className="row-between">
                <span>
                  {monthLabel(text(r.month))} · {text(r.category)} ·{" "}
                  <Value value={r.amount} />
                </span>
                {me.permissions.includes("finance.write") && (
                  <Button onClick={() => open(r)}>{f.edit}</Button>
                )}
              </div>
            ))}
          </Card>
          <Card title={t.weeks}>
            {list(query.data.weeks).length ? (
              list(query.data.weeks).map((w) => (
                <div key={text(w.since)}>
                  <strong>
                    {t.week} {date(text(w.since))}
                  </strong>
                  <Table
                    caption={t.weeks}
                    headings={[
                      f.date,
                      f.counterparty,
                      f.category,
                      f.amount,
                      f.status,
                    ]}
                  >
                    {list(w.items).map((r) => (
                      <tr key={text(r.id)}>
                        <td>{date(text(r.paid_on))}</td>
                        <td>{text(r.counterparty)}</td>
                        <td>{text(r.category)}</td>
                        <td>
                          <Value value={r.amount} />
                        </td>
                        <td>{r.planned ? t.plan : t.actual}</td>
                      </tr>
                    ))}
                  </Table>
                </div>
              ))
            ) : (
              <NoData />
            )}
          </Card>
        </>
      )}
      <Dialog
        open={!!edit}
        onOpenChange={(v) => {
          if (!v) setEdit(null);
        }}
        title={t.plan}
        description={t.planHint}
      >
        <div className="p6-editor">
          <PeriodPicker
            mode="month"
            label={f.month}
            value={month}
            onChange={setMonth}
          />
          <Select
            label={f.category}
            value={category}
            onChange={setCategory}
            options={(dictionary.data?.categories || [])
              .filter((c) => c.direction !== "in")
              .map((c) => ({ value: c.code, label: c.name }))}
          />
          <Input
            label={f.amount}
            value={amount}
            onChange={(e) => setAmount(e.target.value)}
            inputMode="decimal"
          />
          <Failure error={save.error} />
          <Button
            disabled={
              save.isPending ||
              !category ||
              !month ||
              exactAmount(amount) === null ||
              Number(exactAmount(amount)) < 0
            }
            onClick={() => save.mutate(undefined)}
          >
            {f.save}
          </Button>
        </div>
      </Dialog>
    </>
  );
}
