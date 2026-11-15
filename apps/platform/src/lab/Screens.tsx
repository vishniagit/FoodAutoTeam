import { lazy, Suspense } from "react";
import type { ScreenId } from "./content";
import { Skeleton } from "../ui/primitives";
const views = {
  day: lazy(() => import("./screens/Day")),
  products: lazy(() => import("./screens/Products")),
  product: lazy(() => import("./screens/ProductScreen")),
  factory: lazy(() => import("./screens/Factory")),
  editor: lazy(() => import("./Editor")),
  sales: lazy(() => import("./screens/Sales")),
  reports: lazy(() => import("./screens/Reports")),
  tables: lazy(() => import("./screens/Tables")),
  pnl: lazy(() => import("./screens/Pnl")),
  tasks: lazy(() => import("./screens/Tasks")),
};
export default function Screens({ screen }: { screen: ScreenId }) {
  const View = views[screen];
  return (
    <Suspense fallback={<Skeleton rows={8} />}>
      <div data-screen={screen}>
        <View />
      </div>
    </Suspense>
  );
}
