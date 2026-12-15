import { effectiveRoles } from "../../shell/model";
import { FinanceFreshness } from "./FinanceFreshness";
import { useBlockProjection } from "../../experience/block-context";
import { lazyWithRetry as lazy } from "../../ui/lazyWithRetry";
import { OverflowActions } from "../../ui/OverflowActions";
import { FilterBar as Toolbar } from "../../ui/FilterBar";
import {
  PurposeTabs,
  SectionPurpose,
  tabPurpose,
} from "../../experience/SectionPurpose";
import { financeGroups, financePairs, tabs, type Tab } from "./groups";
import { FieldHelp } from "../../help/FieldHelp";
import {
  DrillLink,
  useAddressTab,
  useScreenParams,
  useScreenState,
} from "../../experience/Navigation";
import { useScreenActive } from "../../experience/address";
import { restoreFinanceNavigation } from "./navigation";
import { closingReturn } from "./close-navigation";
import { Suspense, useEffect, useLayoutEffect, useRef, useState } from "react";
import { ChevronDown, ChevronUp } from "lucide-react";
import { useQueryClient } from "@tanstack/react-query";
import { Button, Skeleton, EmptyState, PageHeader } from "../../ui/primitives";
import PeriodPicker from "../../ui/PeriodPicker";
import { Context } from "../../lab/context";
import { defaults } from "../../lib/preferences";
import type { Me } from "../../shell/model";
import { f } from "./copy";
import "./advanced.css";
import { comparisonPeriod, validMonths } from "./model";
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
const tabValues = Object.keys(tabs) as Tab[];
export type { Tab } from "./groups";
const dateBasis: Record<Tab, string> = {
  pnl: f.accrualBasis,
  source: f.accrualBasis,
  budget: f.accrualBasis,
  close: f.accrualBasis,
  calendar: f.cashBasis,
  requests: f.requestBasis,
  supplier: f.supplierBasis,
  costs: f.costBasis,
  lots: f.lotBasis,
  unit: f.unitBasis,
  calculations: f.calculatorBasis,
  marketplace: f.marketBasis,
  payouts: f.payoutDateBasis,
  reconciliation: f.payoutDateBasis,
  expenses: f.expenseBasis,
  structure: f.accrualBasis,
};
export default function Finance({ me }: { me: Me }) {
  const active = useScreenActive();
  const projection = useBlockProjection();
  const navigationKey = `slimteam:finance-navigation:${me.tenant_id}:${me.id}`;
  const [navigation, setNavigation] = useScreenState("navigation", (params) => {
    let saved = null;
    try {
      if (!projection) saved = sessionStorage.getItem(navigationKey);
    } catch {
      /* Storage may be unavailable. */
    }
    return restoreFinanceNavigation(saved, params, Object.keys(tabs));
  });
  const [tab, setTab] = useAddressTab(tabValues, navigation.tab as Tab);
  const params = useScreenParams();
  const months = restoreFinanceNavigation(
    JSON.stringify(navigation),
    params,
    Object.keys(tabs),
  ).months;
  const closeStep = params.get("closeStep");
  const setMonths = (months: string[]) => {
    setNavigation((current) => ({ ...current, months }));
    setTab(tab, { months: months.join(","), month: null }, true);
  };
  useEffect(() => {
    if (!active || projection) return;
    try {
      sessionStorage.setItem(
        navigationKey,
        JSON.stringify({ ...navigation, tab }),
      );
    } catch {
      /* In-memory navigation still works. */
    }
  }, [navigation, navigationKey, active, projection, tab]);
  const [fresh, setFresh] = useState(false);
  const client = useQueryClient();
  const [expanded, setExpanded] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    if (expanded || !active) return;
    const selected = root.current?.querySelector<HTMLElement>(
      '.purpose-tabs [aria-selected="true"]',
    );
    const strip = selected?.closest<HTMLElement>(".purpose-subgroups");
    if (!selected || !strip) return;
    const reveal = () => {
      const area = strip.getBoundingClientRect();
      const bounds = selected.getBoundingClientRect();
      if (bounds.left < area.left || bounds.right > area.right - 32)
        strip.scrollLeft += bounds.left - area.left - 4;
    };
    reveal();
    const observer =
      typeof ResizeObserver !== "undefined" ? new ResizeObserver(reveal) : null;
    observer?.observe(strip);
    return () => observer?.disconnect();
  }, [tab, expanded, active]);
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
  const paired = financePairs[tab];
  const changeTab = (next: Tab) =>
    setTab(next, {
      months: months.join(","),
      month: null,
      closeStep: null,
      source: null,
      pnl: null,
      group: null,
      structure: null,
      provider: null,
    });
  const toolbar = (
    <Toolbar
      count={period ? 1 : 0}
      actions={
        <>
          {tab === "pnl" && (
            <ExportButton
              label="Экспорт"
              body={{ kind: "pnl", months: months.join(",") }}
            />
          )}
          <OverflowActions>
            {tab === "pnl" && (
              <>
                <ExportButton
                  body={{ kind: "pnl", months: months.join(",") }}
                />
                <PrintButton />
              </>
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
          </OverflowActions>
        </>
      }
    >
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
  );
  const panel = (
    <section
      id="finance-panel"
      aria-label={tabs[tab]}
      className="stack dashboard-gap"
      tabIndex={-1}
    >
      <div className="p6-context" data-close-step={!!closeStep}>
        <div className="field-label-with-help p6-date-basis">
          <span>{dateBasis[tab]}</span>
          {["pnl", "calendar"].includes(tab) && (
            <FieldHelp
              title={tab === "pnl" ? f.report : f.dds}
              text={tab === "pnl" ? f.accrualHelp : f.cashHelp}
            />
          )}
        </div>
        {paired && !closeStep && (
          <DrillLink
            className="purpose-related"
            href={`/finance?tab=${paired}&months=${months.join(",")}`}
            title={tabs[paired]}
          />
        )}
        {tab !== "close" && closeStep && (
          <DrillLink
            href={closingReturn(month, closeStep)}
            title={f.backToClose}
          />
        )}
        {valid && (tab === "pnl" || tab === "structure") && (
          <p className="muted small">{comparisonPeriod(months)}</p>
        )}
      </div>
      {tab !== "pnl" && toolbar}
      <FinanceFreshness
        kinds={
          tab === "unit"
            ? ["prices", "finance", "unit_sheet", "fulfillment"]
            : tab === "marketplace"
              ? ["finance"]
              : tab === "pnl" || tab === "structure" || tab === "budget"
                ? ["finance", "tonya", "unit_sheet"]
                : tab === "calendar" || tab === "expenses"
                  ? ["tonya"]
                  : []
        }
        scope={tab === "unit" ? "unit" : "finance"}
      />
      {!valid && (
        <p role="alert" className="p6-error">
          {f.distinct}
        </p>
      )}

      {valid && (
        <Suspense fallback={<Skeleton rows={6} />}>
          {tab === "source" ? (
            <SourceDrill month={month} />
          ) : tab === "pnl" ? (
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
  );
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
      <div
        ref={root}
        className="stack dashboard-gap p6-finance"
        data-testid="finance"
        data-expanded={expanded}
        data-finance-tab={tab}
      >
        <PageHeader
          title={f.section}
          subtitle=""
          action={
            <>
              <SectionPurpose purpose={tabPurpose<Tab>(financeGroups, tab)} />
              {tab === "pnl" && toolbar}
            </>
          }
        />
        <PurposeTabs
          groups={financeGroups}
          labels={tabs}
          allowed={tabValues}
          tab={tab}
          afterList={
            <Button
              className="p6-more"
              aria-expanded={expanded}
              icon={
                expanded ? <ChevronUp size={16} /> : <ChevronDown size={16} />
              }
              onClick={() => setExpanded(!expanded)}
            >
              {expanded ? "Свернуть" : "Все разделы"}
            </Button>
          }
          onChange={(next) => {
            changeTab(next);
            setExpanded(false);
          }}
          label={f.tabLabel}
        >
          {panel}
        </PurposeTabs>
      </div>
    </Context.Provider>
  );
}
