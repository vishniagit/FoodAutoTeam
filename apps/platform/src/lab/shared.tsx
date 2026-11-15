import { copy2 } from "../i18n/iteration2";
import { motion } from "motion/react";
import { date } from "../lib/format";
import { msg } from "../i18n/ru";
import { lazy, Suspense } from "react";
import { Check } from "lucide-react";
import { data, type Task } from "./content";
import { useLab } from "./context";
import {
  Badge,
  MarketplaceTag,
  Avatar,
  Skeleton,
  type Tone,
} from "../ui/primitives";
const Chart = lazy(() => import("../ui/Chart"));
export function ChartPreview({
  values = data.trend,
  type = "line",
  label = msg("dinamika_vyruchki"),
  labels,
  unit,
  series,
}: {
  values?: number[];
  type?: "line" | "bar";
  label?: string;
  labels?: string[];
  unit?: string;
  series?: import("../ui/Chart").ChartSeries[];
}) {
  return (
    <Suspense fallback={<Skeleton rows={4} />}>
      <Chart
        values={values}
        label={label}
        type={type}
        labels={labels}
        unit={unit}
        series={series}
      />
    </Suspense>
  );
}
export function MarketRow({ market }: { market: string }) {
  return <MarketplaceTag market={market} />;
}
export function TaskList({ tasks }: { tasks: Task[] }) {
  const { inspect } = useLab();
  return (
    <div className="task-list">
      {tasks.map((t) => (
        <motion.button
          layout="position"
          layoutDependency={tasks}
          initial={false}
          transition={{ duration: 0.18, ease: [0.2, 0, 0, 1] }}
          className={
            t.id.startsWith("local-") ? "task-line row-new" : "task-line"
          }
          key={t.id}
          onClick={() => inspect(t)}
        >
          <span
            className={`task-check ${t.status === msg("gotovo") ? "complete" : ""}`}
          >
            {t.status === msg("gotovo") && <Check size={12} />}
          </span>
          <span className="grow">
            <strong>{t.title}</strong>
            <small>
              {t.group} · {t.due ? date(t.due) : copy2.s006}
            </small>
          </span>
          <Badge tone={t.priority === msg("vysokii") ? "warning" : "neutral"}>
            {t.status}
          </Badge>
          {t.overdueDays ? (
            <Badge tone="danger">
              {t.overdueDays}
              {copy2.s175}
            </Badge>
          ) : null}
          <Avatar name={t.owner} initials={t.initials} />
        </motion.button>
      ))}
    </div>
  );
}
export const tone = (value: string): Tone =>
  ["warning", "danger", "success", "info"].includes(value)
    ? (value as Tone)
    : "neutral";
