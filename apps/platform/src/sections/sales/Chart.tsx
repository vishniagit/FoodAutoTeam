import { lazy, Suspense } from "react";
import type { ComponentProps } from "react";
import type ChartType from "../../ui/Chart";
import { Context, type LabContext } from "../../lab/context";
import { Skeleton, EmptyState } from "../../ui/primitives";
import { sales as t } from "./copy";
import { hasValues } from "./model";
const Chart = lazy(() => import("../../ui/Chart"));
// Chart only reads chartPatterns. No prototype fixtures or values enter a live chart.
const context: LabContext = {
  role: "head",
  theme: "light",
  accent: "green",
  density: "comfort",
  direction: "a",
  chartPatterns: false,
  productId: "",
  preference: () => {},
  navigate: () => {},
  openProduct: () => {},
  inspect: () => {},
};
export default function SalesChart(props: ComponentProps<typeof ChartType>) {
  if (
    !hasValues(
      props.series ?? [{ id: "wb", label: props.label, values: props.values }],
    )
  )
    return <EmptyState title={t.noData} reason={t.missingReason} />;
  return (
    <Context.Provider value={context}>
      <Suspense fallback={<Skeleton rows={5} />}>
        <Chart {...props} />
      </Suspense>
    </Context.Provider>
  );
}
