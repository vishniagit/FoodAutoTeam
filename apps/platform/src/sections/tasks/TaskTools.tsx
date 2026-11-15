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
  const [tab, setTab] = useState("templates");
  return (
    <div className="stack p16-tools">
      <Tabs
        label={t.templates}
        value={tab}
        onChange={setTab}
        items={[
          { value: "templates", label: t.templates },
          { value: "recurring", label: t.recurring },
          { value: "approvals", label: t.approvals },
          { value: "duties", label: f3.duties },
        ]}
      />
      {tab === "templates" ? (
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
