import { calculationValues, useCalculationSettings } from "../settings/calculation-model";
import { displayFilters, useDisplaySettings } from "../settings/display-model";
import { calculations as parameters } from "../settings/calculation-copy";
import { SavedViews } from "../../ui/SavedViews";
import { lazyWithRetry as lazy } from "../../ui/lazyWithRetry";
import Fulfillment from "./Fulfillment";
import { f1 } from "./f1-copy";
import { FilterBar as Toolbar } from "../../ui/FilterBar";
import { Tabs } from "../../ui/ContentTabs";
import { Menu } from "../../ui/overlays";
import { Button } from "../../ui/primitives";
import { ChevronDown } from "lucide-react";
import { useAddressTab, useScreenState, useScreenParams } from "../../experience/Navigation";
import { useState } from "react";
import { type Me, type SearchItem } from "../../shell/model";
import { p12 as t } from "../../i18n/p12";
import { Input, Select } from "../../ui/primitives";
import { availableTabs, legacyMarketplaceTabs, type Tab } from "./model";
import { ProcurementOrders } from "./ProcurementOrders";
import { ProcurementSuppliers } from "./ProcurementSuppliers";
import ProcurementOperations from "./ProcurementOperations";
import { procurementTabs, type ProcurementTab } from "./procurement-model";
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
  const primary = ["replenishment", "stock", "orders", "suppliers"] as const;
  const allTabs = [...new Set<Tab | ProcurementTab>([...primary.filter(value => allowed.includes(value)), ...allowed, ...extra])];
  const tabLabel = (value: Tab | ProcurementTab) =>
    value in procurementTabs ? procurementTabs[value as keyof typeof procurementTabs] : t.tabs[value as Tab];
  const groups = [
    { label: f1.groups.daily, values: ["marketplace", "stuck", "turnover", "lots"] },
    { label: f1.groups.buying, values: ["shipments", "risks"] },
    { label: f1.groups.setup, values: ["conditions", "parameters", "warehouse", "fulfillment", "quarantine", "issues"] },
  ];
  const legacy = legacyMarketplaceTabs[params.get("tab") ?? ""];
  const [tab, setTab] = useAddressTab(allTabs, legacy ? "marketplace" : allowed[0] ?? "stock");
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
  return (
    <div className="p12-supply stack dashboard-gap">
      {!allowed.includes("replenishment") && (
        <p className="muted">{t.noSupply}</p>
      )}
      <div className="p12-tabs section-tabs p12-section-tabs">
        <Tabs
          afterList={
            <>
              <div className="section-tab-menus">
                {groups.map(({ label, values }) => {
                  const entries = allTabs.filter(value => values.includes(value));
                  return entries.length > 0 && (
                    <Menu key={label} trigger={<Button variant="ghost" icon={<ChevronDown size={16} />}>{label}</Button>}
                      items={entries.map(value => ({
                        label: tabLabel(value),
                        action: () => { setTab(value, { selected: null }); setFocus(""); },
                      }))} />
                  );
                })}
              </div>
              {tab !== "fulfillment" && (
              <Toolbar search={<Input
                label={t.search}
                placeholder={t.searchPlaceholder}
                value={search}
                onChange={(e) => {
                  setSearch(e.target.value);
                  setFocus("");
                }}
              />}>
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
            onChange={(v) => setProvider(v as typeof provider)}
          />
        )}
        {tab === "marketplace" && (
          <Select
            label={u22.supply.groupBy}
            value={group}
            options={marketplaceGroups.map((value) => ({ value, label: u22.supply.groups[value] }))}
            onChange={(v) => setGroup(marketplaceGroup(v))}
          />
        )}
        {tab === "marketplace" && group !== "warehouses" && (
          <Select
            label={t.horizon}
            value={days}
            options={daysOptions}
            onChange={setDays}
          />
        )}
              </Toolbar>
              )}
            </>
          }
          label={t.supply}
          value={tab}
          onChange={(v) => {
            setTab(v as Tab | ProcurementTab, { selected: null });
            setFocus("");
          }}
          items={allTabs.filter(value => primary.some(item => item === value) || value === tab).map((value) => ({
            value,
            label: tabLabel(value),
            content:
              tab !== value ? undefined : value === "marketplace" ? (
                <MarketplaceStock
                  provider={provider}
                  group={group}
                  days={Number(days)}
                  search={search}
                  select={select}
                />
              ) : value === "fulfillment" ? (
                <Fulfillment me={me} />
              ) : value === "warehouse" ? (
                <Warehouse search={search} select={select} me={me} />
              ) : value === "orders" ? (
                <ProcurementOrders me={me} search={search} select={select} />
              ) : value === "suppliers" ? (
                <ProcurementSuppliers me={me} search={search} />
              ) : value in procurementTabs ? (
                <ProcurementOperations
                  key={value}
                  tab={value as Exclude<ProcurementTab, "orders" | "suppliers">}
                  search={search}
                />
              ) : (
                <SupplyView
                  key={value}
                  tab={value as Tab}
                  me={me}
                  search={search}
                  provider={provider}
                  days={Number(days)}
                  focus={focus}
                  select={select}
                />
              ),
          }))}
        />
      </div>
    </div>
  );
}
