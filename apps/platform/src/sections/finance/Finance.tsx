<<<<<<< HEAD
<<<<<<< HEAD
||||||| d70083f
=======
import { OverflowActions } from "../../ui/OverflowActions";
import { system } from "../../i18n/system";
import { FilterBar as Toolbar } from "../../ui/FilterBar";
import { SectionTabs } from "../../ui/SectionTabs";
>>>>>>> platform/F6a
import { p23 } from "../../i18n/p23";
<<<<<<< HEAD
import { useScreenState } from "../../experience/Navigation";
import { lazy, Suspense, useState } from "react";
||||||| 241cff4
import { lazy, Suspense, useState } from "react";
=======
import { lazy, Suspense, useState, useEffect } from "react";
>>>>>>> platform/F2
||||||| d70083f
import { useScreenState } from "../../experience/Navigation";
import { lazy, Suspense, useState } from "react";
=======
import { useScreenParams } from "../../experience/Navigation";
import { useScreenActive } from "../../experience/address";
import { restoreFinanceNavigation } from "./navigation";
import { lazy, Suspense, useEffect, useState } from "react";
>>>>>>> platform/F6a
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
  sources: ["expenses", "marketplace"],
};
export default function Finance({ me }: { me: Me }) {
<<<<<<< HEAD
<<<<<<< HEAD
  const [tab, setTab] = useScreenState<Tab>("tab", (params) => {
    const requested = params.get("tab");
||||||| 241cff4
  const [tab, setTab] = useState<Tab>(() => {
    const requested = new URLSearchParams(location.search).get("tab");
=======
  const [tab, setTab] = useState<Tab>(() => {
    const requested =
      new URLSearchParams(location.search).get("tab") ||
      sessionStorage.getItem("finance-tab");
>>>>>>> platform/F2
    return requested && Object.hasOwn(tabs, requested)
      ? (requested as Tab)
      : "pnl";
||||||| d70083f
  const [tab, setTab] = useScreenState<Tab>("tab", (params) => {
    const requested = params.get("tab");
    return requested && Object.hasOwn(tabs, requested)
      ? (requested as Tab)
      : "pnl";
=======
  const params=useScreenParams(), active=useScreenActive();
  const navigationKey=`slimteam:finance-navigation:${me.tenant_id}:${me.id}`;
  const [navigation,setNavigation]=useState(()=>{
    let saved=null;
    try{saved=sessionStorage.getItem(navigationKey);}catch{/* Storage may be unavailable. */}
    return restoreFinanceNavigation(saved,params,Object.keys(tabs));
>>>>>>> platform/F6a
  });
  const tab=navigation.tab as Tab, months=navigation.months;
  const setTab=(tab:Tab)=>setNavigation(current=>({...current,tab}));
  const setMonths=(months:string[])=>setNavigation(current=>({...current,months}));
  useEffect(()=>{if(active)try{sessionStorage.setItem(navigationKey,JSON.stringify(navigation));}catch{/* In-memory navigation still works. */}},[navigation,navigationKey,active]);
  const [fresh, setFresh] = useState(false);
<<<<<<< HEAD
<<<<<<< HEAD
  const [months, setMonths] = useScreenState("months", (params) => { const month = params.get("month"); return month && validMonths([month]) ? [month] : previousMonths(lastMonth(), 2); });
||||||| 241cff4
  const [months, setMonths] = useState(() => previousMonths(lastMonth(), 2));
=======
  const [months, setMonths] = useState(() => {
    const saved = (
      new URLSearchParams(location.search).get("months") ||
      sessionStorage.getItem("finance-months") ||
      ""
    ).split(",");
    return validMonths(saved) ? saved : previousMonths(lastMonth(), 2);
  });
  useEffect(() => {
    sessionStorage.setItem("finance-tab", tab);
    sessionStorage.setItem("finance-months", months.join(","));
    const url = new URL(location.href);
    url.searchParams.set("tab", tab);
    url.searchParams.set("months", months.join(","));
    history.replaceState(history.state, "", url);
  }, [tab, months]);
  const group = (Object.keys(groups) as (keyof typeof groups)[]).find((g) =>
    groups[g].includes(tab),
  )!;
  const visibleTabs = groups[group];
>>>>>>> platform/F2
||||||| d70083f
  const [months, setMonths] = useScreenState("months", (params) => { const month = params.get("month"); return month && validMonths([month]) ? [month] : previousMonths(lastMonth(), 2); });
=======
>>>>>>> platform/F6a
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
<<<<<<< HEAD
        <div className="p6-tabs" role="group" aria-label={f.title}>
          {(Object.keys(groups) as (keyof typeof groups)[]).map((id) => (
            <Button
              key={id}
              aria-pressed={group === id}
              onClick={() => setTab(groups[id][0])}
            >
              {f2.groups[id]}
            </Button>
          ))}
        </div>
        <div className="p6-tabs" role="tablist" aria-label={f.title}>
          {Object.entries(tabs)
            .filter(([id]) => visibleTabs.includes(id as Tab))
            .map(([id, title]) => (
              <button
                type="button"
                key={id}
                role="tab"
                id={`finance-tab-${id}`}
                aria-controls="finance-panel"
                aria-selected={tab === id}
                tabIndex={tab === id ? 0 : -1}
                onKeyDown={(e) => {
                  if (
                    !["ArrowRight", "ArrowLeft", "Home", "End"].includes(e.key)
                  )
                    return;
                  e.preventDefault();
                  const keys = (Object.keys(tabs) as Tab[]).filter((id) =>
                    visibleTabs.includes(id),
                  );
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
||||||| d70083f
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
=======
        <SectionTabs value={tab} onChange={(value) => setTab(value as Tab)} label={f.title}
          items={Object.entries(tabs).map(([value, label]) => ({value, label}))}
          groups={[
            {label: system.financeGroups[0], values: ["pnl", "close", "expenses", "calendar"]},
            {label: system.financeGroups[1], values: ["structure", "unit", "costs", "lots", "budget", "calculations", "source"]},
            {label: system.financeGroups[2], values: ["payouts", "marketplace", "reconciliation", "requests", "supplier"]},
          ]}/>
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
>>>>>>> platform/F6a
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
