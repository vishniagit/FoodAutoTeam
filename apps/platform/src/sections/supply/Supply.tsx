import { calculationValues, useCalculationSettings } from "../settings/calculation-model";
import { displayFilters, useDisplaySettings } from "../settings/display-model";
import { calculations as parameters } from "../settings/calculation-copy";
import { SavedViews } from "../../ui/SavedViews";
import { lazyWithRetry as lazy } from "../../ui/lazyWithRetry";
import Fulfillment from "./Fulfillment";
import { FilterBar as Toolbar } from "../../ui/FilterBar";
import { PurposeTabs, SectionPurpose, tabPurpose } from "../../experience/SectionPurpose";
import { supplyGroups, supplyPairs, supplyTabs, type SupplyTab } from "./groups";
import { DrillLink, useAddressTab, useScreenState, useScreenParams } from "../../experience/Navigation";
import { useState } from "react";
import { type Me, type SearchItem } from "../../shell/model";
import { p12 as t } from "../../i18n/p12";
import { Input, PageHeader, Select } from "../../ui/primitives";
import { availableTabs, legacyMarketplaceTabs, type Tab } from "./model";
import { ProcurementOrders } from "./ProcurementOrders";
import { ProcurementSuppliers } from "./ProcurementSuppliers";
import ProcurementOperations from "./ProcurementOperations";
import ProcurementParameters from "./ProcurementParameters";
import { procurementTabs } from "./procurement-model";
import "./supply.css";
import MarketplaceStock from "./MarketplaceStock";
import { marketplaceGroup, marketplaceGroups, marketplaceProvider, type MarketplaceGroup } from "./marketplace-model";
import { u22 } from "../../i18n/u22";
import { SupplyView } from "./SupplyView";
import { Warehouse } from "./Warehouse";

export const Chart = lazy(() => import("../../ui/Chart"));

export const providers = [
  { value: "all", label: t.all },
  { value: "wb", label: t.wb },
  { value: "ozon", label: t.ozon },
  { value: "ym", label: t.ym },
];

export default function Supply({
  me,
  select,
}: {
  me: Me;
  select: (item: SearchItem) => void;
}) {
  const allowed = availableTabs(me);
  const params = useScreenParams();
  const [focus, setFocus] = useState(params.get("selected") ?? "");
  const extra = me.permissions.includes("procurement.read")
    ? (Object.keys(procurementTabs) as (keyof typeof procurementTabs)[])
    : me.permissions.includes("suppliers.read") &&
        me.permissions.includes("catalog.read")
      ? ["conditions" as const]
      : [];
  const allTabs = [...allowed, ...extra];
  const legacy = legacyMarketplaceTabs[params.get("tab") ?? ""];
  const [tab, setTab] = useAddressTab(allTabs, legacy ? "marketplace" : allowed[0] ?? "stock");
  const changeTab = (next: SupplyTab) => {
    setTab(next, { selected: null, missing: null, bulk: null });
    setFocus("");
  };
  const [group, setGroup] = useScreenState<MarketplaceGroup>("group", () =>
    legacy ? legacy.group : marketplaceGroup(params.get("group")),
  );
  const defaultDisplay = displayFilters(useDisplaySettings());
  const [search, setSearch] = useScreenState("search", () => params.get("q") ?? ""),
    [provider, setProvider] = useState<"all" | "wb" | "ozon" | "ym">(() =>
      legacy ? legacy.provider : marketplaceProvider(params.get("provider") ?? defaultDisplay.provider),
    ),
    [selectedDays, setDays] = useState(() => params.get("days") ?? "");
  const wbProductStock = tab === "marketplace" && group === "products" && provider !== "ozon" && provider !== "ym";
  const settings = useCalculationSettings(wbProductStock);
  const configured = calculationValues(settings.data, "wb")["stock.wb_ship_days"];
  const customDays = wbProductStock && typeof configured === "number" ? String(configured) : "28";
  const daysOptions = t.daysOptions.some(option => option.value === customDays) ? [...t.daysOptions] :
    [...t.daysOptions, { value: customDays, label: parameters.horizon(Number(customDays)) }];
  const days = daysOptions.some(option => option.value === selectedDays) ? selectedDays : customDays;
  const paired = supplyPairs[tab];
  const [expanded, setExpanded] = useState(false);
  return (
    <div className="p12-supply stack dashboard-gap">
      <PageHeader
        title={t.supply}
        subtitle=""
        action={<SectionPurpose purpose={tabPurpose<SupplyTab>(supplyGroups, tab)} />}
      />
      {!allowed.includes("replenishment") && <p className="muted">{t.noSupply}</p>}
      <button type="button" className="st-supply-toggle" aria-expanded={expanded}
        onClick={() => setExpanded(open => !open)}>
        <span>{supplyTabs[tab]}</span>
        <span>{expanded ? "Свернуть разделы" : "Все разделы"}</span>
      </button>
      <PurposeTabs
        groups={supplyGroups}
        labels={supplyTabs}
        allowed={allTabs}
        tab={tab}
        onChange={(next: SupplyTab) => { changeTab(next); setExpanded(false); }}
        label={t.supply}
        afterList={
          <>
            {paired && allTabs.includes(paired) && (
              <DrillLink className="purpose-related" href={`/supply?tab=${paired}`} title={supplyTabs[paired]} />
            )}
            {tab !== "fulfillment" && (
              <Toolbar search={
                <Input
                  label={t.search}
                  placeholder={t.searchPlaceholder}
                  value={search}
                  onChange={(e) => {
                    setSearch(e.target.value);
                    setFocus("");
                  }}
                />
              }>
                {["suppliers", "replenishment", "stock"].includes(tab) && (
                  <SavedViews
                    key={tab === "suppliers" ? "suppliers" : "supply"}
                    me={me}
                    registry={tab === "suppliers" ? "suppliers" : "supply"}
                    tableIds={
                      tab === "suppliers"
                        ? ["supply.procurement.suppliers"]
                        : ["supply.replenishment", "supply.stock"]
                    }
                    state={{ tab, search, provider, days }}
                    defaults={{
                      tab: tab === "suppliers" ? "suppliers" : "replenishment",
                      search: "",
                      provider: "all",
                      days: "28",
                    }}
                    onChange={(state) => {
                      const nextTab = state.tab as Tab;
                      const nextSearch = String(state.search ?? "");
                      const nextProvider = marketplaceProvider(String(state.provider ?? "all"));
                      const nextDays = String(state.days ?? "28");
                      if (allTabs.includes(nextTab) && nextTab !== tab)
                        setTab(nextTab, { q: nextSearch || null, provider: nextProvider, days: nextDays, selected: null });
                      setSearch(nextSearch);
                      setProvider(nextProvider);
                      setDays(nextDays);
                      setFocus("");
                    }}
                  />
                )}
                {["stock", "turnover", "replenishment", "marketplace"].includes(tab) && (
                  <Select
                    label={tab === "marketplace" ? u22.supply.marketplace : t.provider}
                    value={provider}
                    options={providers}
                    onChange={(value) => setProvider(value as typeof provider)}
                  />
                )}
                {tab === "marketplace" && (
                  <Select
                    label={u22.supply.groupBy}
                    value={group}
                    options={marketplaceGroups.map((value) => ({ value, label: u22.supply.groups[value] }))}
                    onChange={(value) => setGroup(marketplaceGroup(value))}
                  />
                )}
                {tab === "marketplace" && group !== "warehouses" && (
                  <Select label={t.horizon} value={days} options={daysOptions} onChange={setDays} />
                )}
              </Toolbar>
            )}
          </>
        }
      >
        {tab === "marketplace" ? (
          <MarketplaceStock provider={provider} group={group} days={Number(days)} search={search} select={select} />
        ) : tab === "fulfillment" ? (
          <Fulfillment me={me} />
        ) : tab === "warehouse" ? (
          <Warehouse search={search} select={select} me={me} />
        ) : tab === "orders" ? (
          <ProcurementOrders me={me} search={search} select={select} />
        ) : tab === "suppliers" ? (
          <ProcurementSuppliers me={me} search={search} />
        ) : tab === "parameters" ? (
          <ProcurementParameters key={`${params.get("missing")}-${params.get("bulk")}`} search={search}
            initiallyMissing={params.get("missing") === "true"} launchBulk={params.get("bulk") === "true"} />
        ) : tab in procurementTabs ? (
          <ProcurementOperations key={tab} tab={tab as Exclude<keyof typeof procurementTabs, "orders" | "suppliers" | "parameters">} search={search} />
        ) : (
          <SupplyView key={tab} tab={tab as Tab} me={me} search={search} provider={provider}
            days={Number(days)} focus={focus} select={select} />
        )}
      </PurposeTabs>
    </div>
  );
}
