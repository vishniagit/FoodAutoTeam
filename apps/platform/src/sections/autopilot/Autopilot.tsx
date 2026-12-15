import { OverviewStrip } from "../../ui/primitives";
import TaskRules from "./TaskRules";
import Automations from "../automation/Automations";
import { DryRunBanner } from "../../ui/DataWarning";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { result, type Me, type SearchItem } from "../../shell/model";
import { Button, EmptyState, Toolbar } from "../../ui/primitives";
import { Tabs } from "../../ui/ContentTabs";
import { useScreenParams } from "../../experience/Navigation";
import { State } from "../../ui/Operations";
import { t } from "./copy";
import { queryKey, type Rule, type Tab } from "./model";
import "./autopilot.css";
import { RuleList } from "./RuleList";
import { RuleEditor } from "./RuleEditor";
import { RuleTrial } from "./RuleTrial";
import { Decisions } from "./Decisions";

export default function Autopilot({
  me,
  select,
}: {
  me: Me;
  select: (item: SearchItem) => void;
}) {
  const linkedRule = useScreenParams().get("rule");
  const [showAllRules, setShowAllRules] = useState(false);
  const [tab, setTab] = useState<Tab | "task-rules" | "automations">(() =>
    (new URLSearchParams(location.search).get("tab") || "rules") as Tab | "task-rules" | "automations"),
    [editing, setEditing] = useState<Rule | "new" | null>(null),
    [trial, setTrial] = useState<Rule | null>(null);
  const rules = useQuery({
    queryKey: [...queryKey, "rules"],
    enabled: tab !== "automations",
    queryFn: ({ signal }) => result(api.GET("/v3/autopilot/rules", { signal })),
    staleTime: 60_000,
  });
  const liveWrites = me.live_writes;
  const allRules = rules.data?.items ?? [];
  const matchingRules = linkedRule && !showAllRules
    ? allRules.filter(rule => `${rule.provider}:${rule.kind}` === linkedRule)
    : [];
  const visibleRules = matchingRules.length ? matchingRules : allRules;
  return (
    <div className="autopilot stack dashboard-gap" data-autopilot={tab}>
      <DryRunBanner liveWrites={liveWrites} />
      <Tabs
        label={t.title}
        value={tab}
        onChange={(value) => setTab(value as Tab | "task-rules" | "automations")}
        items={[
          ...(["rules", "queue", "journal"] as const).map((value) => ({
            value,
            label: t[value],
          })),
          { value: "task-rules", label: t.taskRules },
          { value: "automations", label: t.automations },
        ]}
      />
      {tab === "automations" ? <><p className="muted">{t.automationsHint}</p><Automations me={me} /></> : tab === "task-rules" ? (
        <><p className="muted">{t.taskRulesHint}</p><TaskRules /></>
      ) : tab === "rules" ? (
        <>
          <Toolbar>
            <p className="muted">{t.hint}</p>
            <Button onClick={() => void rules.refetch()}>{t.refresh}</Button>
            {matchingRules.length > 0 && <Button onClick={() => setShowAllRules(true)}>{t.allMarketplaceRules}</Button>}
            {rules.data?.can_configure && (
              <Button variant="primary" onClick={() => setEditing("new")}>
                {t.newRule}
              </Button>
            )}
          </Toolbar>
          <State query={rules} />
          {!!visibleRules.length && (
            <OverviewStrip label="Показанные правила" metrics={[
              { label: "Всего правил", value: visibleRules.length },
              { label: "Включено", value: visibleRules.filter(rule => rule.enabled).length },
              { label: "Отключено", value: visibleRules.filter(rule => !rule.enabled).length },
              { label: "Площадок", value: new Set(visibleRules.map(rule => rule.provider).filter(Boolean)).size },
            ]} />
          )}
          {rules.data &&
            (rules.data.items.length ? (
              <RuleList items={visibleRules} trial={setTrial} editBids={rules.data.can_configure_bids}
                edit={rules.data.can_configure ? setEditing : undefined} />
            ) : (
              <EmptyState title={t.noRules} reason={t.noRulesReason} />
            ))}
        </>
      ) : (
        <Decisions
          key={tab}
          liveWrites={liveWrites}
          journal={tab === "journal"}
          rules={rules.data?.items ?? []}
          canDecide={rules.data?.can_decide ?? false}
          canRead={me.permissions.includes("mp_actions.read")}
          select={select}
        />
      )}
      {editing && (
        <RuleEditor
          rule={editing === "new" ? null : editing}
          accountOptions={rules.data?.accounts ?? []}
          campaignOptions={rules.data?.wb_campaigns ?? []}
          editBids={rules.data?.can_configure_bids ?? false}
          close={() => setEditing(null)}
        />
      )}
      {trial && (
        <RuleTrial
          rule={trial}
          canCreate={(trial.kind === "ads_bid" ? rules.data?.can_configure_bids : rules.data?.can_configure) ?? false}
          close={() => setTrial(null)}
          created={() => {
            setTrial(null);
            setTab("queue");
          }}
        />
      )}
    </div>
  );
}
