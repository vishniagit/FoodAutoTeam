import { effectiveRoles } from "../../shell/model";
import ApprovalTemplates from "./ApprovalTemplates";
import { t1 } from "./t1-copy";
import { useQueryClient } from "@tanstack/react-query";
import { sessionKey, type Me } from "../../shell/model";
import { useState } from "react";
import { Tabs } from "../../ui/overlays";
import DecisionDuties from "./DecisionDuties";
import { f3 } from "../autopilot/f3-copy";
import Templates from "./Templates";
import Recurring from "./Recurring";
import Approvals from "./Approvals";
import { tt as t } from "./tools-copy";
import "./task-tools.css";
export default function TaskTools() {
  const me = useQueryClient().getQueryData<Me>(sessionKey);
  const admin =
    me && effectiveRoles(me).includes("admin") || me?.permissions.includes("tasks.admin");
  const [tab, setTab] = useState("templates");
  return (
    <div className="stack p16-tools">
      <Tabs
        label={t.templates}
        value={tab}
        onChange={setTab}
        items={[
          ...(admin ? [{ value: "chains", label: t1.templates }] : []),
          { value: "templates", label: t.templates },
          { value: "recurring", label: t.recurring },
          { value: "approvals", label: t.approvals },
          { value: "duties", label: f3.duties },
        ]}
      />
      {tab === "chains" ? (
        <ApprovalTemplates />
      ) : tab === "templates" ? (
        <Templates />
      ) : tab === "recurring" ? (
        <Recurring />
      ) : tab === "duties" ? (
        <DecisionDuties />
      ) : (
        <Approvals />
      )}
    </div>
  );
}
