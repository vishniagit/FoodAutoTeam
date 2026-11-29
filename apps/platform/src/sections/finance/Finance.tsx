import { effectiveRoles } from "../../shell/model";
import { SourceFreshness } from "../../explain/SourceFreshness";
import { useBlockProjection } from "../../experience/block-context";
import { lazyWithRetry as lazy } from "../../ui/lazyWithRetry";
import { OverflowActions } from "../../ui/OverflowActions";
import { FilterBar as Toolbar } from "../../ui/FilterBar";
import { SectionTabs } from "../../ui/SectionTabs";
import { p23 } from "../../i18n/p23";
import { DrillLink, useAddressTab, useScreenParams, useScreenState } from "../../experience/Navigation";
import { useScreenActive } from "../../experience/address";
import { restoreFinanceNavigation } from "./navigation";
import { closingReturn } from "./close-navigation";
import { Suspense, useEffect, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Button, Skeleton, EmptyState } from "../../ui/primitives";
import PeriodPicker from "../../ui/PeriodPicker";
import { Context } from "../../lab/context";
import { defaults } from "../../lib/preferences";
import type { Me } from "../../shell/model";
import { f2 } from "./f2Copy";
import { f } from "./copy";
import { a } from "./advanced-copy";
import "./advanced.css";
import { validMonths } from "./model";
import { financeKey } from "./shared";
import { ExportButton } from "./InputShared";
import { PrintButton } from "../reports/ExportPrint";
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
const groups: Record<keyof typeof f2.groups, Tab[]> = {
  result: ["pnl", "budget", "structure", "unit", "close"],
  money: ["calendar", "payouts", "reconciliation", "requests", "supplier"],
  costs: ["costs", "lots", "calculations"],
  sources: ["expenses", "marketplace", "source"],
};
export default function Finance({ me }: { me: Me }) {
  const active=useScreenActive();
  const projection = useBlockProjection();
  const navigationKey=`slimteam:finance-navigation:${me.tenant_id}:${me.id}`;
  const [navigation,setNavigation]=useScreenState("navigation", (params)=>{
    let saved=null;
    try{if (!projection) saved=sessionStorage.getItem(navigationKey);}catch{/* Storage may be unavailable. */}
    return restoreFinanceNavigation(saved,params,Object.keys(tabs));
  });
  const [tab, setTab] = useAddressTab(Object.keys(tabs) as Tab[], navigation.tab as Tab);
  const params = useScreenParams();
  const months = restoreFinanceNavigation(JSON.stringify(navigation), params, Object.keys(tabs)).months;
  const closeStep = params.get("closeStep");
  const setMonths = (months: string[]) => {
    setNavigation(current => ({ ...current, months }));
    setTab(tab, { months: months.join(","), month: null }, true);
  };
  useEffect(()=>{
    if (!active || projection) return;
    try{sessionStorage.setItem(navigationKey,JSON.stringify({...navigation, tab}));}catch{/* In-memory navigation still works. */}
  },[navigation,navigationKey,active,projection,tab]);
  const [fresh, setFresh] = useState(false);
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
        role: effectiveRoles(me)[0],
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
        <SectionTabs value={tab} onChange={(value) => setTab(value as Tab, { months: months.join(","), month: null, closeStep: null, source: null, pnl: null })} label={f.title}
          items={Object.entries(tabs).map(([value, label]) => ({value, label}))}
          groups={Object.entries(groups).map(([value, values]) => ({label: f2.groups[value as keyof typeof groups], values}))}/>
        {tab !== "close" && closeStep && (
          <DrillLink href={closingReturn(month, closeStep)} title={f.backToClose} />
        )}
        <Toolbar actions={<OverflowActions>          {tab === "pnl" && (
            <><ExportButton body={{ kind: "pnl", months: months.join(",") }} /><PrintButton /></>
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
</OverflowActions>}>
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
        </Toolbar>
        <SourceFreshness kinds={
          tab === "unit" ? ["prices", "finance", "unit_sheet", "fulfillment"] :
          tab === "marketplace" ? ["finance"] :
          tab === "pnl" || tab === "structure" || tab === "budget" ? ["finance", "tonya", "unit_sheet"] :
          tab === "calendar" || tab === "expenses" ? ["tonya"] : []
        } />
        {!valid && (
          <p role="alert" className="p6-error">
            {f.distinct}
          </p>
        )}
        <section
          id="finance-panel"
          role="tabpanel"
          aria-label={tabs[tab]}
          className="stack dashboard-gap"
          tabIndex={-1}
        >
          {valid && (
            <Suspense fallback={<Skeleton rows={6} />}>
              {tab === "source" ? <SourceDrill month={month}/> : tab === "pnl" ? (
                <Pnl
                  writable={me.permissions.includes("finance.write")}
                  months={months}
                  fresh={fresh}
                  close={() => setTab("close")}
                />
              ) : tab === "close" ? (
                <Closing month={month} me={me} />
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
