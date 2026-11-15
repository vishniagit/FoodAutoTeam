import { p23 } from "../../i18n/p23";
import { useScreenState } from "../../experience/Navigation";
import { lazy, Suspense, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Button, Skeleton, Toolbar, EmptyState } from "../../ui/primitives";
import PeriodPicker from "../../ui/PeriodPicker";
import { Context } from "../../lab/context";
import { defaults } from "../../lib/preferences";
import type { Me } from "../../shell/model";
import { f } from "./copy";
import { a } from "./advanced-copy";
import "./advanced.css";
import { lastMonth, previousMonths, validMonths } from "./model";
import { financeKey } from "./shared";
import { ExportButton } from "./InputShared";
const Calendar = lazy(() => import("./Calendar"));
import Pnl from "./Pnl";
import "./finance.css";
const Closing = lazy(() => import("./Closing"));
const Expenses = lazy(() => import("./Expenses"));
const Structure = lazy(() =>
  import("./Readouts").then((m) => ({ default: m.Structure })),
);
const Unit = lazy(() =>
  import("./Readouts").then((m) => ({ default: m.Unit })),
);
const Payouts = lazy(() =>
  import("./Readouts").then((m) => ({ default: m.Payouts })),
);
const Costs = lazy(() => import("./Costs"));
const MarketplaceFinance = lazy(() => import("./MarketplaceFinance"));
const PayoutReconciliation = lazy(() => import("./PayoutReconciliation"));
const RequestWorkflow = lazy(() => import("./RequestWorkflow"));
const SupplierPaymentsAdvanced = lazy(
  () => import("./SupplierPaymentsAdvanced"),
);
const LotFinance = lazy(() => import("./LotFinance"));
const BudgetPlan = lazy(() => import("./BudgetPlan"));
const CalculationHub = lazy(() => import("./CalculationHub"));
const SourceDrill = lazy(() => import("./SourceDrill"));
const tabs = { ...f.tabs, ...a.tabs, source: p23.sourceDetails };
export type Tab = keyof typeof tabs;
export default function Finance({ me }: { me: Me }) {
  const [tab, setTab] = useScreenState<Tab>("tab", (params) => {
    const requested = params.get("tab");
    return requested && Object.hasOwn(tabs, requested)
      ? (requested as Tab)
      : "pnl";
  });
  const [fresh, setFresh] = useState(false);
  const [months, setMonths] = useScreenState("months", (params) => { const month = params.get("month"); return month && validMonths([month]) ? [month] : previousMonths(lastMonth(), 2); });
  const client = useQueryClient();
  if (!me.permissions.includes("finance.read"))
    return <EmptyState title={f.denied} reason={f.readonly} />;
  const month = months.at(-1)!;
  const period = ![
    "costs",
    "payouts",
    "reconciliation",
    "requests",
    "supplier",
    "lots",
    "calculations",
  ].includes(tab);
  const comparison = tab === "pnl" || tab === "structure" || tab === "calendar";
  const valid = !period || validMonths(comparison ? months : [month]);
  return (
    <Context.Provider
      value={{
        ...defaults,
        ...me.prefs,
        role: me.roles[0],
        chartPatterns: false,
        preference: () => {},
        productId: "",
        navigate: () => {},
        openProduct: () => {},
        inspect: () => {},
        theme: document.documentElement.dataset.theme || "light",
      }}
    >
      <div className="stack dashboard-gap p6-finance" data-testid="finance">
        <div className="p6-tabs" role="tablist" aria-label={f.title}>
          {Object.entries(tabs).map(([id, title]) => (
            <button
              type="button"
              key={id}
              role="tab"
              id={`finance-tab-${id}`}
              aria-controls="finance-panel"
              aria-selected={tab === id}
              tabIndex={tab === id ? 0 : -1}
              onKeyDown={(e) => {
                if (!["ArrowRight", "ArrowLeft", "Home", "End"].includes(e.key))
                  return;
                e.preventDefault();
                const keys = Object.keys(tabs) as Tab[];
                const index = keys.indexOf(tab);
                const next =
                  e.key === "Home"
                    ? keys[0]
                    : e.key === "End"
                      ? keys.at(-1)!
                      : keys[
                          (index +
                            (e.key === "ArrowRight" ? 1 : -1) +
                            keys.length) %
                            keys.length
                        ];
                setTab(next);
                document.getElementById(`finance-tab-${next}`)?.focus();
              }}
              onClick={() => setTab(id as Tab)}
            >
              {title}
            </button>
          ))}
        </div>
        <Toolbar>
          {period &&
            (comparison ? (
              <PeriodPicker
                mode="months"
                label={f.month}
                value={months}
                onChange={setMonths}
              />
            ) : (
              <PeriodPicker
                mode="month"
                label={f.month}
                value={month}
                onChange={(value) => setMonths([value])}
              />
            ))}
          {tab === "pnl" && (
            <ExportButton body={{ kind: "pnl", months: months.join(",") }} />
          )}
          <span className="grow" />
          <Button
            onClick={() => {
              setFresh(true);
              void client.invalidateQueries({ queryKey: financeKey });
            }}
          >
            {f.refresh}
          </Button>
        </Toolbar>
        {!valid && (
          <p role="alert" className="p6-error">
            {f.distinct}
          </p>
        )}
        <section
          id="finance-panel"
          role="tabpanel"
          aria-labelledby={`finance-tab-${tab}`}
          className="stack dashboard-gap"
          tabIndex={0}
        >
          {valid && (
            <Suspense fallback={<Skeleton rows={6} />}>
              {tab === "source" ? <SourceDrill month={month}/> : tab === "pnl" ? (
                <Pnl
                  months={months}
                  fresh={fresh}
                  close={() => setTab("close")}
                />
              ) : tab === "close" ? (
                <Closing month={month} me={me} go={setTab} />
              ) : tab === "expenses" ? (
                <Expenses month={month} me={me} />
              ) : tab === "calendar" ? (
                <Calendar months={months} me={me} />
              ) : tab === "structure" ? (
                <Structure months={months} />
              ) : tab === "unit" ? (
                <Unit month={month} />
              ) : tab === "payouts" ? (
                <Payouts />
              ) : tab === "marketplace" ? (
                <MarketplaceFinance month={month} me={me} />
              ) : tab === "reconciliation" ? (
                <PayoutReconciliation me={me} />
              ) : tab === "requests" ? (
                <RequestWorkflow me={me} month={month} />
              ) : tab === "supplier" ? (
                <SupplierPaymentsAdvanced me={me} />
              ) : tab === "lots" ? (
                <LotFinance me={me} />
              ) : tab === "budget" ? (
                <BudgetPlan me={me} month={month} />
              ) : tab === "calculations" ? (
                <CalculationHub me={me} />
              ) : (
                <Costs me={me} />
              )}
            </Suspense>
          )}
        </section>
      </div>
    </Context.Provider>
  );
}
