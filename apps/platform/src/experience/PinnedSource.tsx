import { lazyWithRetry as lazy } from "../ui/lazyWithRetry";
import { useExperience } from "./context";
import type { PinnedBlock } from "./blocks";
import type { Me } from "../shell/model";
import { EmptyState } from "../ui/primitives";
import { blockText } from "./blocks";
import { requestObjectTask } from "../ui/InteractionHost";
const Sales = lazy(() => import("../sections/sales/Sales"));
const Finance = lazy(() => import("../sections/finance/Finance"));
const Products = lazy(() => import("../sections/products/Products"));
const Product = lazy(() => import("../sections/products/ProductScreen"));
const Supply = lazy(() => import("../sections/supply/Supply"));
const Insights = lazy(() => import("../sections/insights/Insights"));
const Feedback = lazy(() => import("../sections/feedback/Feedback"));
const Team = lazy(() => import("../sections/team/Team"));
const NewProducts = lazy(() => import("../sections/new-products/NewProducts"));
const Reports = lazy(() => import("../sections/reports/Reports"));
export default function PinnedSource({
  me,
  pin,
}: {
  me: Me;
  pin: PinnedBlock;
}) {
  const experience = useExperience()!;
  const section = pin.route.split("/")[1],
    id = pin.route.split("/")[2];
  const props = {
    me,
    go: experience.go,
    select: experience.open,
    inspect: experience.inspect,
    update: experience.update,
  };
  if (section === "sales") return <Sales {...props} />;
  if (section === "finance") return <Finance me={me} />;
  if (section === "products")
    return id ? <Product id={id} /> : <Products {...props} />;
  if (section === "supply") return <Supply {...props} />;
  if (section === "insights")
    return (
      <Insights
        {...props}
        create={(context) =>
          requestObjectTask({ title: context.title, href: pin.route })
        }
      />
    );
  if (section === "feedback") return <Feedback {...props} />;
  if (section === "team") return <Team {...props} id={id} />;
  if (section === "new-products") return <NewProducts {...props} />;
  if (section === "reports") return <Reports {...props} id={id} />;
  return (
    <EmptyState title={blockText.missing} reason={blockText.missingReason} />
  );
}
