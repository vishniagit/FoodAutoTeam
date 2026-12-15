import { totalValue, type PnlMonth } from "./model";

// Money in the P&L contract is a decimal string. Reconcile in kopecks, including
// above Number.MAX_SAFE_INTEGER. Only lengths and percentages use floating point.
function kopecks(value: string | null) {
  if (!value || !/^-?\d+(\.\d{1,2})?$/.test(value)) return null;
  const [whole, fraction = ""] = value.split(".");
  return BigInt(whole + fraction.padEnd(2, "0"));
}

export const factors = {
  revenue: "Чистая выручка",
  goods: "Себестоимость",
  marketplace: "Площадки и доставка",
  promotion: "Реклама",
  other: "Прочие расходы",
} as const;
type Factor = keyof typeof factors;

function category(group: string, code: string): Factor | null {
  if (code === "delivery") return "marketplace";
  if (group === "company" || group === "depreciation") return "other";
  if (
    group === "revenue" ||
    group === "goods" ||
    group === "marketplace" ||
    group === "promotion"
  )
    return group;
  return null;
}

function readMonth(data: PnlMonth) {
  const total = data.totals.find((t) => t.key === "operating_profit");
  const profit = kopecks(totalValue(total));
  if (!total || profit == null) return null;
  const gross = kopecks(
    totalValue(data.totals.find((t) => t.key === "gross_profit")),
  );
  const revenue = kopecks(
    totalValue(data.totals.find((t) => t.key === "net_revenue")),
  );
  const margin =
    revenue && revenue > 0n ? (Number(profit) / Number(revenue)) * 100 : null;
  const codes = new Set(total.row_codes);
  const known = new Map<string, { factor: Factor; impact: bigint }>();
  let sum = 0n;
  let incomplete = 0;
  for (const row of data.rows) {
    if (!codes.has(row.code) || row.contributing === false) continue;
    const factor = category(row.group, row.parent_code ?? row.code);
    if (!factor || ![1, -1].includes(row.sign)) return null;
    const amount = kopecks(row.amount);
    if (!row.complete || amount == null) {
      incomplete++;
    }
    if (amount === null) continue;
    const impact = amount * BigInt(row.sign);
    known.set(row.code, { factor, impact });
    sum += impact;
  }
  // Do not infer withheld figures from a residual or show an unreconciled chart.
  if (known.size !== total.known_count || sum !== profit) return null;
  return {
    month: data.month,
    profit,
    gross,
    margin,
    known,
    incomplete,
    provisional: !total.complete || data.status !== "closed" || incomplete > 0,
  };
}

export function profitBridge(current: PnlMonth, previous?: PnlMonth) {
  const end = readMonth(current);
  if (!end) return null;
  const start = previous ? readMonth(previous) : null;
  const change = start ? end.profit - start.profit : null;
  const steps = (Object.keys(factors) as Factor[]).map((key) => {
    const amounts = (snapshot: typeof end) => {
      const entries = Array.from(snapshot.known).filter(
        ([, row]) => row.factor === key,
      );
      const value = entries.length
        ? entries.reduce((sum, [, row]) => sum + row.impact, 0n)
        : null;
      return { value, codes: entries.map(([code]) => code) };
    };
    const after = amounts(end);
    const before = start ? amounts(start) : null;
    const different =
      before !== null &&
      (before.codes.length !== after.codes.length ||
        before.codes.some((code) => !after.codes.includes(code)));
    const value = start
      ? after.value !== null && before?.value != null
        ? after.value - before.value
        : null
      : after.value;
    return {
      key,
      label: factors[key] + (different ? " *" : ""),
      before: before?.value ?? null,
      after: after.value,
      value,
      different,
    };
  });

  // Compare only disclosed subtotals. A change in the set of sources is
  // marked separately and suppresses causal commentary. A completely missing
  // subtotal cannot be replaced with zero, even when its counterpart is known.
  const comparable = !steps.some(
    (step) => step.different && step.value === null,
  );
  const different = steps.some((step) => step.different);
  return { start, end, steps, change, comparable, different };
}
export type Bridge = NonNullable<ReturnType<typeof profitBridge>>;

export const rate = (difference: bigint, base: bigint) =>
  base === 0n ? null : (Number(difference) / Math.abs(Number(base))) * 100;

export function waterfall(bridge: Bridge) {
  const { start, end, steps, comparable } = bridge;
  if (!start || !comparable) return null;
  let running = start.profit;
  const bars = steps.flatMap((step) => {
    if (step.value === null) return [];
    const from = running;
    running += step.value;
    return [{ label: step.label, amount: step.value, from, to: running }];
  });
  if (running !== end.profit) return null;
  const levels = [start.profit, ...bars.map((bar) => bar.to)];
  const min = levels.reduce((a, b) => (a < b ? a : b));
  const max = levels.reduce((a, b) => (a > b ? a : b));
  const range = max - min;
  // Show a labelled scale break only for small changes on a positive base.
  const cut = min - range / 4n;
  const unit = 10n ** BigInt(Math.max(0, cut.toString().length - 2));
  const floor =
    range && min > range ? (cut / unit) * unit : min < 0n ? min : 0n;
  const ceiling = max > 0n ? max : 0n;
  const height = ceiling - floor || 1n;
  const position = (v: bigint) => (Number(v - floor) / Number(height)) * 100;
  const base = floor > 0n ? floor : 0n;
  return {
    floor,
    zero: position(base),
    bars: [
      {
        label: start.month,
        amount: start.profit,
        from: base,
        to: start.profit,
      },
      ...bars,
      { label: end.month, amount: end.profit, from: end.profit, to: base },
    ].map((bar) => ({
      ...bar,
      bottom: Math.min(position(bar.from), position(bar.to)),
      height: Math.abs(position(bar.to) - position(bar.from)),
      connector: position(bar.to),
    })),
  };
}
