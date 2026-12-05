import * as Tabs from "@radix-ui/react-tabs";
import { useId, type ReactNode } from "react";
import { Badge } from "../ui/primitives";
import "./section-purpose.css";

export type Purpose = "input" | "report";
export type PurposeGroup<T extends string> = {
  purpose: Purpose;
  name?: string;
  tabs: readonly T[];
};

const rowNames = { input: "Внести", report: "Смотреть" };
const badges = { input: "Заполнение", report: "Отчёт · только просмотр" };

export function SectionPurpose({ purpose }: { purpose?: Purpose }) {
  return purpose ? <Badge>{badges[purpose]}</Badge> : null;
}

export function tabPurpose<T extends string>(groups: readonly PurposeGroup<T>[], tab: T) {
  return groups.find((group) => group.tabs.includes(tab))?.purpose;
}

export function PurposeTabs<T extends string>({
  groups, labels, allowed, tab, onChange, children, afterList, label,
}: {
  groups: readonly PurposeGroup<T>[];
  labels: Record<T, string>;
  allowed: readonly T[];
  tab: T | "";
  onChange: (tab: T) => void;
  children: ReactNode;
  afterList?: ReactNode;
  label: string;
}) {
  const id = useId();
  const values = (purpose: Purpose) =>
    groups.filter((group) => group.purpose === purpose)
      .map((group) => ({ ...group, tabs: group.tabs.filter((value) => allowed.includes(value)) }))
      .filter((group) => group.tabs.length);

  return (
    <Tabs.Root value={tab} onValueChange={(value) => onChange(value as T)} activationMode="manual" className="stack dashboard-gap">
      <Tabs.List className="purpose-tabs" aria-label={label}>
        {(["input", "report"] as const).map((purpose) => {
          const row = values(purpose);
          const rowId = `${id}-${purpose}`;
          return row.length > 0 && (
            <div className="purpose-row" key={purpose} data-purpose={purpose} role="presentation">
              <span className="purpose-row-name" id={rowId} aria-hidden="true">{rowNames[purpose]}</span>
              <div className="purpose-subgroups" role="presentation">
                {row.map((group, index) => {
                  const groupId = `${rowId}-${index}`;
                  return (
                    <div className="purpose-subgroup" key={group.name ?? purpose} role="presentation">
                      {group.name && <span className="purpose-subgroup-name" id={groupId} aria-hidden="true">{group.name}</span>}
                      <div className="purpose-choices" role="presentation">
                        {group.tabs.map((value) => (
                          <Tabs.Trigger key={value} className="tab" value={value} data-tab={value}
                            aria-describedby={group.name ? `${rowId} ${groupId}` : rowId}>
                            {labels[value]}
                          </Tabs.Trigger>
                        ))}
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          );
        })}
      </Tabs.List>
      {afterList}
      {allowed.map((value) => (
        <Tabs.Content key={value} value={value}>
          {value === tab ? children : null}
        </Tabs.Content>
      ))}
      {!tab && children}
    </Tabs.Root>
  );
}
