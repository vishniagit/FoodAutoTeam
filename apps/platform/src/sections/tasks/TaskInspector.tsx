import { useState, type ReactNode } from "react";
import { SidePanel } from "../../ui/SidePanel";
import { Tabs } from "../../ui/overlays";
import { Button } from "../../ui/primitives";
import { NavIcon } from "../../ui/NavIcon";
import { v6 } from "../../i18n/v6";
import { p3 } from "../../i18n/p3";
import type { SearchItem } from "../../shell/model";
import TaskDetails from "./TaskDetails";
export default function TaskInspector({
  id,
  title,
  close,
  select,
  actions,
}: {
  id?: string;
  title: string;
  close: () => void;
  select: (item: SearchItem) => void;
  actions?: ReactNode;
}) {
  const [tab, setTab] = useState("details");
  const fullPage = () => {
    if (id) select({ kind: "task", id, title });
  };
  return (
    <SidePanel
      open={!!id}
      close={close}
      title={title}
      description={v6.object}
      icon={<NavIcon id="tasks" />}
      className="task-inspector object-inspector inspector"
      href={id ? `/tasks/${id}` : undefined}
      onFullPage={fullPage}
      actions={actions}
      tabs={
        <Tabs
          value={tab}
          onChange={setTab}
          label={p3.tasks}
          items={[
            { value: "details", label: v6.taskDetails },
            { value: "activity", label: v6.activity },
          ]}
        />
      }
      footer={
        <Button
          variant="primary"
          onClick={tab === "details" ? () => setTab("activity") : fullPage}
        >
          {tab === "details" ? v6.activity : v6.fullPage}
        </Button>
      }
    >
      {id && (
        <TaskDetails
          key={id}
          id={id}
          select={select}
          mode={tab === "details" ? "details" : "activity"}
        />
      )}
    </SidePanel>
  );
}
