import { lazyWithRetry as lazy } from "../../ui/lazyWithRetry";
import { Suspense } from "react";
import type { ComponentProps } from "react";
import { useChartGuidance } from "../../ui/use-chart-guidance";
import type ChartType from "../../ui/Chart";
import { Context, type LabContext } from "../../lab/context";
import { Skeleton } from "../../ui/primitives";
const Chart = lazy(() => import("../../ui/Chart"));
// Chart only reads chartPatterns. No prototype fixtures or values enter a live chart.
const context: LabContext = {
  role: "head",
  theme: "light",
  accent: "graphite",
  density: "comfort",
  direction: "b",
  chartPatterns: false,
  productId: "",
  preference: () => {},
  navigate: () => {},
  openProduct: () => {},
  inspect: () => {},
};
export default function SalesChart(props: ComponentProps<typeof ChartType>) {
  const selected = props.reportQuery?.filters?.provider;
  const provider =
    selected?.length === 1 && ["wb", "ozon", "ym"].includes(String(selected[0]))
      ? (selected[0] as "wb" | "ozon" | "ym")
      : "all";
  const guidance = useChartGuidance(
    props.id === "sales.daily" ? props.period : undefined,
    "revenue",
    provider,
  );
  return (
    <Context.Provider value={context}>
      <Suspense fallback={<Skeleton rows={5} />}>
        <Chart {...props} guidance={guidance.data} />
      </Suspense>
    </Context.Provider>
  );
}
