import { useState } from "react";
import { date, moneyWithoutKopecks } from "../../lib/format";
import type { components } from "../../api/schema";
type Me = components["schemas"]["Me"];
type SearchItem = components["schemas"]["SearchItem"];
import { Button, Input, MarketplaceTag, marketplaceLabel as providerName } from "../../ui/primitives";

import { Dialog } from "../../ui/overlays";
import { DrillLink } from "../../experience/Navigation";
import { taskRef } from "../tasks/model";
import { pulse, type Targets } from "./pulse";
import type { Day } from "./model";
import "./pulse.css";

const format = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 2 });
const axis = new Intl.NumberFormat("ru-RU", {
  notation: "compact",
  maximumFractionDigits: 1,
});
const due = new Intl.DateTimeFormat("ru-RU", {
  timeZone: "Europe/Moscow",
  day: "2-digit",
  month: "short",
  hour: "2-digit",
  minute: "2-digit",
});
type Data = ReturnType<typeof pulse>;

function Chart({
  data,
  scale,
  caption,
}: {
  data: Data;
  scale: number;
  caption: string;
}) {
  const { actual, comparison, labels } = data;
  const values = [...actual, ...comparison].filter(
    (v): v is number => v !== null,
  );
  if (!actual.some((v) => v !== null))
    return (
      <p>
        За эти даты нет продаж с доступными значениями. Выберите другой период
        или площадку.
      </p>
    );
  const high = Math.max(0, ...values),
    low = Math.min(0, ...values);
  const y = (v: number) => 155 - (140 * (v - low)) / (high - low || 1);
  const x = (i: number) => 82 + (i * 482) / (labels.length - 1);
  const line = (points: Data["actual"]) =>
    points
      .map((v, i) =>
        v === null
          ? ""
          : (i && points[i - 1] !== null ? "L" : "M") + x(i) + " " + y(v),
      )
      .join(" ");
  return (
    <svg
      viewBox="0 0 590 194"
      className="st-trend"
      role="img"
      aria-label={caption}
    >
      {[0, 0.5, 1].map((f) => {
        const v = low + (high - low || 1) * f;
        return (
          <g key={f}>
            <path d={`M82 ${y(v)} H565`} stroke="currentColor" opacity=".22" />
            <text x="72" y={y(v) + 5} textAnchor="end">
              {axis.format(v / scale)}
            </text>
          </g>
        );
      })}
      {data.cumulative && (
        <path
          d={line(actual) + ` L564 ${y(0)} H82 Z`}
          fill="var(--st-lime)"
          opacity=".10"
        />
      )}
      <path
        d={line(comparison)}
        stroke="var(--st-dim)"
        fill="none"
        strokeWidth="2"
        strokeDasharray="5 4"
      />
      <path
        d={line(actual)}
        stroke="var(--st-lime)"
        strokeWidth="3"
        fill="none"
      />
      {labels.map((d, i) => {
        const v = actual[i];
        return (
          <g key={d}>
            {v !== null && (
              <circle
                cx={x(i)}
                cy={y(v)}
                r={labels.length > 14 ? 2.5 : 4}
                fill="var(--st-lime)"
              >
                <title>
                  {date(d)} · {format.format(v / scale)}
                </title>
              </circle>
            )}
            {(i === labels.length - 1 ||
              (i % Math.ceil(labels.length / 7) === 0 &&
                labels.length - 1 - i >= labels.length / 11)) && (
              <text x={x(i)} y="183" textAnchor="middle">
                {date(d).slice(0, 5)}
              </text>
            )}
          </g>
        );
      })}
    </svg>
  );
}

function Plan({
  providers,
  targets,
  period,
  unit,
  apply,
}: {
  providers: string[];
  targets: Targets | null;
  period: string;
  unit: string;
  apply: (targets: Targets | null) => void;
}) {
  const [open, setOpen] = useState(false);
  const scale = unit === "₽" ? 100 : 1;
  return (
    <>
      <Button
        aria-label={targets ? "Изменить план" : "Задать план"}
        onClick={() => setOpen(true)}
      >
        <span className="st-plan-label">
          {targets ? "Изменить план" : "Задать план"}
        </span>
        <span className="st-plan-short">План</span>
      </Button>
      <Dialog
        open={open}
        onOpenChange={setOpen}
        title="Личный план продаж"
        description={
          period +
          " · " +
          unit +
          ". План действует в этой вкладке для выбранных дат и не меняет бюджет компании."
        }
      >
        <form
          className="stack"
          onSubmit={(e) => {
            e.preventDefault();
            const form = new FormData(e.currentTarget);
            const plan = Object.fromEntries(
              providers.map((p) => [
                p,
                Math.round(Number(form.get(p)) * scale),
              ]),
            );
            apply(plan);
            setOpen(false);
          }}
        >
          {providers.map((p) => (
            <Input
              key={p}
              name={p}
              type="number"
              min="0"
              max="999999999999"
              step={1 / scale}
              required
              label={providerName(p) + " · " + unit}
              defaultValue={
                targets?.[p] !== undefined ? targets[p] / scale : undefined
              }
            />
          ))}
          <div className="row">
            <Button type="submit" variant="primary">
              Применить план
            </Button>
            {targets && (
              <Button
                type="button"
                onClick={() => {
                  apply(null);
                  setOpen(false);
                }}
              >
                Сбросить план
              </Button>
            )}
          </div>
        </form>
      </Dialog>
    </>
  );
}

function loadPlan(key: string, providers: string[]): Targets | null {
  try {
    const obj = JSON.parse(sessionStorage.getItem(key) ?? "null");
    return obj &&
      providers.every(
        (p) => Number.isSafeInteger(obj[p]) && obj[p] >= 0 && obj[p] <= 1e14,
      )
      ? obj
      : null;
  } catch {
    return null;
  }
}

export function SalesPulse({ day, me }: { day: Day; me: Me }) {
  const [days, setDays] = useState(7);
  const [channel, setChannel] = useState("all");
  const financial =
    day.visible_blocks.includes("finance") &&
    me.permissions.includes("finance.read");
  const metric = financial ? "revenue" : "units";
  const unit = financial ? "₽" : "шт.";
  const scale = financial ? 100 : 1;
  const providers = day.sales.providers.map((s) => s.provider);
  const filter = providers.includes(channel) ? channel : "all";
  const key = JSON.stringify([
    "slimteam:personal-plan",
    me.tenant_id,
    me.id,
    day.sales.period.until,
    days,
    metric,
    providers,
  ]);
  const [plans, setPlans] = useState<Record<string, Targets | null>>({});
  const targets = Object.hasOwn(plans, key)
    ? plans[key]
    : loadPlan(key, providers);
  const data = pulse(day, days, metric, filter, targets);
  const { start, end, rows, amount, reference, delta, partial, provisional } =
    data;
  const period = date(start) + " – " + date(end);
  const show = (v: number | null) =>
    v === null ? "—" : format.format(v / scale);
  const cost = (v: number) =>
    financial ? moneyWithoutKopecks(v / 100) : show(v) + " шт.";
  const max = Math.max(1, ...rows.map((r) => Math.abs(r.delta ?? 0)));
  const lead = [...rows]
    .filter((r) => r.delta !== null && r.delta !== 0)
    .sort((a, b) => Math.abs(b.delta!) - Math.abs(a.delta!))[0];
  const previous = targets ? "План" : "Прошлый период";
  const title = financial ? "Выручка" : "Продажи";
  const caption = data.cumulative ? "С начала периода" : "По дням";
  const headline =
    amount === null
      ? "Для итога не хватает данных"
      : partial || provisional
        ? delta !== null
          ? (targets ? "Отклонение от плана " : "Разница к прошлому периоду ") +
            (delta > 0 ? "+" : "") +
            cost(delta)
          : title + " · предварительные данные"
        : delta === null
          ? "Нет данных для сравнения"
          : targets
            ? delta === 0
              ? "План выполнен"
              : delta < 0
                ? "До плана не хватило " + cost(-delta)
                : "План превышен на " + cost(delta)
            : delta === 0
              ? "Без изменений к прошлому периоду"
              : (delta < 0 ? "Снижение на " : "Рост на ") +
                cost(Math.abs(delta));
  return (
    <section className="st-pulse" aria-label="Динамика продаж">
      <div className="st-filters">
        <strong>
          {period}{" "}
          <small>
            Данные на{" "}
            {due.format(new Date(day.computed_at ?? day.generated_at))} МСК
          </small>
        </strong>
        <select
          aria-label="Период продаж"
          value={days}
          onChange={(e) => setDays(Number(e.target.value))}
        >
          {[7, 14, 30].map((n) => (
            <option key={n} value={n}>
              {n} дней
            </option>
          ))}
        </select>
        <select
          aria-label="Площадка для сравнения"
          value={filter}
          onChange={(e) => setChannel(e.target.value)}
        >
          <option value="all">Все площадки</option>
          {providers.map((p) => (
            <option key={p} value={p}>
              {providerName(p)}
            </option>
          ))}
        </select>
        {!!providers.length && (
          <Plan
            key={key}
            providers={providers}
            targets={targets}
            period={period}
            unit={unit}
            apply={(v) => {
              setPlans((old) => ({ ...old, [key]: v }));
              try {
                if (v) sessionStorage.setItem(key, JSON.stringify(v));
                else sessionStorage.removeItem(key);
              } catch {
                /* Keep the in-memory view when storage is disabled. */
              }
            }}
          />
        )}
      </div>
      <div aria-live="polite">
        <h2>{headline}</h2>
        <p>
          {partial
            ? "Предварительные данные. Учтены только известные значения."
            : provisional
              ? "Последние дни ещё загружаются. Итоги могут измениться."
              : lead
                ? `${providerName(lead.provider)} · ${lead.delta! > 0 ? "рост" : "снижение"} на ${cost(Math.abs(lead.delta!))} ${targets ? "относительно плана" : "к прошлому периоду"}.`
                : ""}{" "}
          {targets
            ? "Личный план распределён по дням равномерно."
            : partial || provisional || lead
              ? ""
              : "Сравнение с предыдущим периодом."}
        </p>
      </div>
      <div className="st-analysis">
        <div className="st-plot">
          <div className="st-plot-head">
            <span>
              {title} за {days} дней
            </span>
            <span className="st-key">
              <i />
              Факт <i />
              {previous}
            </span>
          </div>
          <strong>{amount === null ? "Нет итога" : cost(amount)}</strong>
          <div className="st-plot-head">
            <span>
              {reference === null
                ? "Нет базы сравнения"
                : previous + " · " + cost(reference)}
            </span>
            {targets &&
              reference !== null &&
              reference > 0 &&
              amount !== null &&
              !partial &&
              !provisional && (
                <b>{format.format((amount * 100) / reference)} % плана</b>
              )}
            <span>
              {caption}, {unit}
            </span>
          </div>
          <Chart
            data={data}
            scale={scale}
            caption={caption + ", " + unit + ". " + period}
          />
        </div>
        <div className="st-channels">
          <h3>
            Вклад площадок <small>· {unit}</small>
          </h3>
          <div className="st-matrix">
            <div>
              <span>Площадка</span>
              <span>Факт</span>
              <span>{targets ? "План" : "Ранее"}</span>
              <span>Разница</span>
            </div>
            {rows.map((r) => (
              <div key={r.provider}>
                <DrillLink
                  href={`/sales?period=${start}:${end}&provider=${r.provider}&compare=previous_period`}
                  title={providerName(r.provider)}
                >
                  <MarketplaceTag market={r.provider} />
                </DrillLink>
                <span>{show(r.amount)}</span>
                <span>{show(r.ref)}</span>
                <b className={(r.delta ?? 0) < 0 ? "negative" : "positive"}>
                  {(r.delta ?? 0) > 0 ? "+" : ""}
                  {show(r.delta)}
                </b>
                <div className="st-bar">
                  {r.delta !== null && (
                    <i
                      className={r.delta < 0 ? "negative" : "positive"}
                      style={{ width: (Math.abs(r.delta) * 50) / max + "%" }}
                    />
                  )}
                </div>
              </div>
            ))}
            <div>
              <strong>Итого</strong>
              <strong>{show(amount)}</strong>
              <strong>{show(reference)}</strong>
              <strong>
                {(delta ?? 0) > 0 ? "+" : ""}
                {show(delta)}
              </strong>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}

export function Today({
  day,
  select,
}: {
  day: Day;
  select: (item: SearchItem) => void;
}) {
  const tasks = day.tasks.items
    .filter((t) => !["done", "cancelled"].includes(t.status))
    .sort((a, b) => (a.due_at ?? "z").localeCompare(b.due_at ?? "z"))
    .slice(0, 3);
  if (!tasks.length) return null;
  return (
    <section className="st-today">
      <div>
        <h2>Что решить сегодня</h2>
        <DrillLink title="Мои задачи →" href="/tasks?scope=mine" />
      </div>
      {tasks.map((task) => (
        <article key={task.id}>
          <div>
            <strong>{task.title}</strong>
            <small>{task.product?.name ?? task.source_name}</small>
          </div>
          <span>{task.assignee_name ?? "Без исполнителя"}</span>
          <time
            className={
              task.due_at && Date.parse(task.due_at) < Date.now()
                ? "negative"
                : ""
            }
            dateTime={task.due_at ?? undefined}
          >
            {task.due_at
              ? due.format(new Date(task.due_at)) + " МСК"
              : "Без срока"}
          </time>
          <Button
            onClick={() => select(taskRef(task))}
            aria-label={"Открыть задачу " + task.title}
          >
            Открыть
          </Button>
        </article>
      ))}
    </section>
  );
}
