import { MoreHorizontal } from "lucide-react";
import { Menu } from "./overlays";
import { Tabs } from "./ContentTabs";
import { Button } from "./primitives";
import { usePhoneLayout } from "./usePhoneLayout";
import { system as t } from "../i18n/system";
import type { ReactNode } from "react";

export type SectionTab = { value: string; label: string; content?: ReactNode };
export function SectionTabs({
  value,
  onChange,
  items,
  groups,
  label,
  filters,
}: {
  value: string;
  onChange: (value: string) => void;
  items: SectionTab[];
  groups: { label: string; values: string[] }[];
  label: string;
  filters?: ReactNode;
}) {
  const phone = usePhoneLayout();
  const primary = groups[0]?.values ?? items.map((i) => i.value);
  const visible = phone
    ? items
    : items.filter((i) => primary.includes(i.value) || i.value === value);
  const menus = (
    <div className="section-tab-menus">
      {!phone &&
        groups.slice(1).map((group) => (
          <Menu
            key={group.label}
            trigger={
              <Button
                variant="ghost"
                aria-label={`${t.more}: ${group.label}`}
                icon={<MoreHorizontal size={16} />}
              >
                {group.label}
              </Button>
            }
            items={items
              .filter((i) => group.values.includes(i.value))
              .map((i) => ({
                label: i.label,
                action: () => onChange(i.value),
              }))}
          />
        ))}
    </div>
  );
  return (
    <div className="section-tabs">
      <Tabs
        value={value}
        onChange={onChange}
        items={visible}
        label={label}
        afterList={
          <>
            {menus}
            {filters}
          </>
        }
      />
    </div>
  );
}
