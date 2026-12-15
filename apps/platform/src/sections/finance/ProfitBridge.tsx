import { useId } from "react";
import { ArrowDown, TriangleAlert } from "lucide-react";
import { DrillLink } from "../../experience/Navigation";
import { formatPct } from "../../lib/format";
import { useDisplaySettings } from "../settings/display-model";
import { f } from "./copy";
import { comparisonMonth, monthLabel, type PnlMonth } from "./model";
import { profitBridge, rate, waterfall, type Bridge } from "./profit-bridge";
import "./profit-bridge.css";

const abs = (v: bigint) => (v < 0n ? -v : v);
const tone = (v: bigint | null) =>
  v == null || !v ? undefined : v < 0n ? "loss" : "gain";

function amount(value: bigint, signed = false, round = false) {
  const magnitude = abs(value);
  const fraction = magnitude % 100n;
  const rubles = (magnitude + (round ? 50n : 0n)) / 100n;
  const sign =
    round && rubles === 0n
      ? ""
      : value < 0n
        ? "−"
        : signed && value > 0n
          ? "+"
          : "";
  return (
    sign +
    rubles.toLocaleString("ru-RU") +
    (fraction && !round ? "," + String(fraction).padStart(2, "0") : "")
  );
}

function pct(value: number | null) {
  return value == null ? f.unknown : (value > 0 ? "+" : "") + formatPct(value);
}

function label(month: string) {
  const text = monthLabel(month).replace(/ г\.$/, "");
  return text[0].toUpperCase() + text.slice(1);
}

function marginText({ start, end }: Bridge) {
  if (end.margin === null) return "";
  return start?.margin == null
    ? "Операционная маржа " + formatPct(end.margin) + "."
    : "Операционная маржа " +
        formatPct(start.margin) +
        " → " +
        formatPct(end.margin) +
        ".";
}

function explanation(
  { start, steps, change, different }: Bridge,
  round: boolean,
) {
  if (!start || change === null) return "";
  if (different) return "* В эти группы за два месяца вошли разные статьи.";
  const sorted = steps
    .filter((s) => s.value != null && s.value !== 0n)
    .sort((a, b) => Number(abs(b.value!) - abs(a.value!)));
  const direction = tone(change);
  const main = sorted.find((s) => tone(s.value) === direction);
  const other = sorted.find((s) => tone(s.value) !== direction);
  if (!main) return "";
  return (
    "Вклад в изменение прибыли — " +
    [main, other]
      .map((s) => s && s.label + " " + amount(s.value!, true, round) + " ₽")
      .filter(Boolean)
      .join(" · ")
  );
}

function ProfitChart({ bridge, round }: { bridge: Bridge; round: boolean }) {
  const chart = waterfall(bridge);
  const monthly = !bridge.start;
  const bars = bridge.steps.filter((step) => step.value != null);
  const largest = bars.reduce(
    (max, step) => (abs(step.value!) > max ? abs(step.value!) : max),
    1n,
  );
  return (
    <>
      {chart && (
        <div
          className="ebit-chart"
          role="img"
          aria-label={
            "Влияние на операционную прибыль в рублях. " +
            chart.bars
              .map(({ label: name, amount: value }, index) => {
                const endpoint = index === 0 || index === chart.bars.length - 1;
                return (
                  (endpoint ? label(name) : name) +
                  " " +
                  amount(value, !endpoint, round)
                );
              })
              .join(", ")
          }
        >
          <div className="ebit-titlebar">
            <h3>Как изменилась операционная прибыль</h3>
            <span>Влияние на прибыль, ₽</span>
          </div>
          <div className="ebit-plot">
            {chart.floor < 0n && (
              <div className="ebit-axis" style={{ bottom: chart.zero + "%" }} />
            )}
            {chart.bars.map(
              (
                { label: name, amount: value, bottom, height, connector },
                index,
              ) => {
                const endpoint = index === 0 || index === chart.bars.length - 1;
                const formatted = amount(value, !endpoint, round);
                const compact =
                  formatted.length > 10
                    ? new Intl.NumberFormat("ru-RU", {
                        notation: "compact",
                        maximumFractionDigits: 1,
                        signDisplay: endpoint ? "auto" : "exceptZero",
                      }).format(Number(value) / 100)
                    : formatted;
                return (
                  <div
                    key={name}
                    className="ebit-column"
                    data-effect={endpoint ? undefined : tone(value)}
                  >
                    <span
                      className="ebit-bar"
                      data-cut={endpoint && chart.floor > 0n}
                      style={{ bottom: bottom + "%", height: height + "%" }}
                    />
                    <b
                      style={{ bottom: bottom + height + "%" }}
                      title={formatted + " ₽"}
                    >
                      {compact}
                    </b>
                    {index < chart.bars.length - 1 && (
                      <span
                        className="ebit-link"
                        style={{ bottom: connector + "%" }}
                      />
                    )}
                    <span className="ebit-label">
                      {endpoint ? label(name) : name}
                    </span>
                  </div>
                );
              },
            )}
          </div>
          {chart.floor > 0n && (
            <div className="ebit-scale">
              Шкала начинается с {amount(chart.floor)} ₽
            </div>
          )}
        </div>
      )}
      {bars.length > 0 && (monthly || chart) && (
        <div className="ebit-factors">
          <h3>
            {monthly ? "Из чего сложилась прибыль" : "Что повлияло на прибыль"}
          </h3>
          {bars.map(({ label, value }) => (
            <div key={label} data-effect={tone(value)}>
              <div className="ebit-titlebar">
                <span>{label}</span>
                <b>{amount(value!, true, round)} ₽</b>
              </div>
              <div className="ebit-track" aria-hidden="true">
                <div
                  style={{
                    width: (Number(abs(value!)) / Number(largest)) * 100 + "%",
                  }}
                />
              </div>
            </div>
          ))}
        </div>
      )}
    </>
  );
}

function Comparison({ bridge, round }: { bridge: Bridge; round: boolean }) {
  const { start, end, steps } = bridge;
  if (!start) return null;
  const lines = steps.map(({ label, key, before, after, value }) => {
    const sign = key === "revenue" ? 1n : -1n;
    return {
      label,
      before: before === null ? null : before * sign,
      after: after === null ? null : after * sign,
      difference: value === null ? null : value * sign,
      effect: value,
    };
  });
  if (start.gross != null && end.gross != null) {
    const change = end.gross - start.gross;
    lines.splice(2, 0, {
      label: "Валовая прибыль",
      before: start.gross,
      after: end.gross,
      difference: change,
      effect: change,
    });
  }
  const result = end.profit - start.profit;
  lines.push({
    label: "Операционная прибыль",
    before: start.profit,
    after: end.profit,
    difference: result,
    effect: result,
  });
  return (
    <div className="ebit-comparison">
      <table>
        <caption>Прибыль по месяцам, ₽</caption>
        <thead>
          <tr>
            <th scope="col">Статья</th>
            <th scope="col">{label(start.month)}</th>
            <th scope="col">{label(end.month)}</th>
            <th scope="col">Изменение</th>
            <th scope="col">К {comparisonMonth(start.month)}</th>
          </tr>
        </thead>
        <tbody>
          {lines.map(({ label, before, after, difference, effect }) => (
            <tr key={label} data-subtotal={label === "Валовая прибыль"}>
              <th scope="row">{label}</th>
              <td>
                {before != null ? amount(before, false, round) : f.unknown}
              </td>
              <td>{after != null ? amount(after, false, round) : f.unknown}</td>
              <td>
                {difference != null
                  ? amount(difference, true, round)
                  : f.unknown}
              </td>
              <td data-effect={tone(effect)}>
                {difference != null && before != null
                  ? pct(rate(difference, before))
                  : f.unknown}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function ProfitBridge({
  current,
  previous,
}: {
  current: PnlMonth;
  previous?: PnlMonth;
}) {
  const bridge = profitBridge(current, previous);
  const id = useId();
  const titleId = useId();
  const round = useDisplaySettings()["display.money"] === "До рубля";
  if (!bridge) return null;
  const { start, end, change } = bridge;
  const delta = change !== null && start ? rate(change, start.profit) : null;
  const provisional = end.provisional || start?.provisional;
  const comment = [marginText(bridge), explanation(bridge, round)]
    .filter(Boolean)
    .join(" ");
  const check = end.incomplete || !start?.provisional ? end : start;
  const title =
    change === null || !bridge.comparable
      ? "Операционная прибыль"
      : change === 0n
        ? "Операционная прибыль не изменилась"
        : "Операционная прибыль " +
          (change > 0n ? "выросла" : "снизилась") +
          " на " +
          amount(abs(change), false, round) +
          " ₽";
  return (
    <section
      className="ebit"
      aria-labelledby={titleId}
      data-comparing={!!start && bridge.comparable}
    >
      <div className="ebit-intro">
        <h2 id={titleId}>
          <span className="ebit-headline">{title}</span>
          <span className="ebit-mobile-title">Операционная прибыль</span>
          <strong>{amount(end.profit, false, round)} ₽</strong>
          {change !== null && bridge.comparable && (
            <span className="ebit-mobile-change">
              {amount(change, true, round)} ₽
            </span>
          )}
          {delta !== null && bridge.comparable && (
            <span className="ebit-rate" data-effect={tone(change)}>
              {pct(delta)}
            </span>
          )}
        </h2>
        <p>
          {label(end.month)}
          {start &&
            " к " +
              comparisonMonth(start.month) +
              " " +
              start.month.slice(0, 4)}{" "}
          {comment && " · " + comment}
        </p>
      </div>
      {previous && !start && (
        <p className="small muted">
          Для сравнения за {monthLabel(previous.month)} недостаточно данных.
        </p>
      )}
      {provisional && (
        <div className="ebit-warning">
          <TriangleAlert size={16} aria-hidden="true" />
          <span>
            Предварительный расчёт.
            {check.incomplete > 0 &&
              " " +
                label(check.month) +
                " · непроверенных статей — " +
                check.incomplete +
                ". Учтены только известные суммы."}
          </span>
          <DrillLink
            title="Проверить"
            href={"/finance?tab=close&month=" + check.month}
          />
        </div>
      )}
      <ProfitChart bridge={bridge} round={round} />
      <Comparison bridge={bridge} round={round} />
      <div className="ebit-more">
        <a
          href={"#" + id}
          onClick={(event) => {
            event.preventDefault();
            const target = document.getElementById(id);
            target?.focus({ preventScroll: true });
            target?.scrollIntoView({ block: "start" });
          }}
        >
          Открыть отчёт <ArrowDown size={16} aria-hidden="true" />
        </a>
      </div>
      <span id={id} tabIndex={-1} className="ebit-destination" />
    </section>
  );
}
