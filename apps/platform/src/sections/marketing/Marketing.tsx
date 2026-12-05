import { useState, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { DryRunBanner } from "../../ui/DataWarning";
import { sales } from "../sales/copy";
import { useScreenState } from "../../experience/Navigation";
import type { Me } from "../../shell/model";
import { Tabs } from "../../ui/ContentTabs";
import Calendar from "./Calendar";
import { CreatorEditor, LinkEditor, PlacementPanel } from "./Editors";
import MarketingExpenses from "./Expenses";
import { Creators, Links, Placements } from "./Registries";
import { m } from "./copy";
import type { Creator } from "./model";
import { marketingKey, MarketingState, read } from "./shared";
import "./marketing.css";

const marketingTabs = ["calendar", "placements", "creators", "links", "expenses", "campaigns"] as const;
type Tab = typeof marketingTabs[number];
type Panel = { kind: "placement"; id: string } | { kind: "creator"; row?: Creator } | { kind: "link" };

export function useMarketingTab(me: Me) {
  const canRead = me.permissions.includes("marketing.read");
  return useScreenState<Tab>("marketing:tab", params => {
    const key = params.get("marketing");
    if (!canRead) return "campaigns";
    return marketingTabs.find(tab => tab === key) ?? "calendar";
  });
}

export default function Marketing({ me, campaigns, tab, setTab }: {
  me: Me; campaigns: ReactNode; tab: Tab; setTab: (tab: Tab) => void;
}) {
  return <>
    <nav aria-label={m.breadcrumb} className="m19-breadcrumb">
      <a href="/sales?tab=overview">{sales.title}</a>
      <span aria-hidden="true">›</span>
      <a href="/sales?tab=ads">{m.title}</a>
      <span aria-hidden="true">›</span>
      <span aria-current="page">{m[tab]}</span>
    </nav>
    <h2 className="m19-heading">{m[tab]}</h2>
    {tab === "campaigns" && <DryRunBanner liveWrites={me.live_writes} />}
    {me.permissions.includes("marketing.read")
      ? <MarketingTabs me={me} campaigns={campaigns} tab={tab} setTab={setTab} />
      : campaigns}
  </>;
}

function MarketingTabs({ me, campaigns, tab, setTab }: {
  me: Me; campaigns: ReactNode; tab: Tab; setTab: (tab: Tab) => void;
}) {
  const canWrite = me.permissions.includes("marketing.write");
  const finance = me.permissions.includes("finance.read");
  const [initialPlacement] = useScreenState("marketing-placement", p => p.get("placement") ?? "", true);
  const [panel, setPanel] = useState<Panel | null>(() => initialPlacement ? { kind: "placement", id: initialPlacement === "new" ? "" : initialPlacement } : null);
  const [linkPlacement, setLinkPlacement] = useState("all");
  const [expensePlacement, setExpensePlacement] = useState("");
  const creators = useQuery({ queryKey: [...marketingKey, "creators"], enabled: tab !== "campaigns" || !!panel,
    queryFn: () => read(api.GET("/v3/marketing/creators")) });
  const products = useQuery({ queryKey: [...marketingKey, "products"], enabled: ["calendar", "links"].includes(tab) || !!panel,
    queryFn: () => read(api.GET("/v3/marketing/products")) });
  const placements = useQuery({ queryKey: [...marketingKey, "placements"], enabled: ["placements", "links", "expenses"].includes(tab),
    queryFn: () => read(api.GET("/v3/marketing/placements")) });

  const creatorRows = creators.data ?? [];
  const productRows = products.data ?? [];
  const placementRows = placements.data ?? [];
  const show = (id: string) => setPanel({ kind: "placement", id });
  const close = () => setPanel(null);

  const content = {
    calendar: <Calendar creators={creatorRows} products={productRows} canWrite={canWrite} finance={finance} open={show} />,
    placements: <Placements rows={placementRows} canWrite={canWrite} show={show} create={() => show("")}
      openLinks={id => { setLinkPlacement(id); setTab("links"); }} />,
    creators: <Creators rows={creatorRows} canWrite={canWrite} edit={row => setPanel({ kind: "creator", row })}
      create={() => setPanel({ kind: "creator" })} />,
    links: <Links placements={placementRows} products={productRows} selectedPlacement={linkPlacement} setPlacement={setLinkPlacement}
      canWrite={canWrite} create={() => setPanel({ kind: "link" })} />,
    expenses: <MarketingExpenses placements={placementRows} canWrite={canWrite} finance={finance}
      showPlacement={show} placementId={expensePlacement} clearSelection={() => setExpensePlacement("")} />,
    campaigns,
  };
  const dependencies = {
    calendar: [creators, products], placements: [placements], creators: [creators],
    links: [products, placements], expenses: [placements], campaigns: [],
  }[tab];
  const failed = dependencies.find(q => q.error);
  const tabs = marketingTabs.filter(key => key !== "campaigns" || me.permissions.includes("sales.read"));
  return <div className="m19-marketing" data-help-marketing={tab}>
    <Tabs label={m.title} value={tab} onChange={key => setTab(key as Tab)} items={tabs.map(key => ({
      value: key, label: m[key], content: key === tab ?
        <MarketingState loading={dependencies.some(q => q.isPending)} error={failed?.error ?? null}
          retry={() => failed?.refetch()}>{content[key]}</MarketingState> : undefined,
    }))} />
    {panel?.kind === "placement" && <PlacementPanel identity={panel.id} creators={creatorRows} products={productRows} canWrite={canWrite}
      finance={finance} close={close} findExpense={id => { setExpensePlacement(id); close(); setTab("expenses"); }} />}
    {panel?.kind === "creator" && <CreatorEditor row={panel.row} close={close} />}
    {panel?.kind === "link" && <LinkEditor products={productRows} placements={placementRows} close={close} />}
  </div>;
}
