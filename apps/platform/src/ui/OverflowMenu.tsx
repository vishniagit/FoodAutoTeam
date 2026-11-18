import * as Menu from "@radix-ui/react-dropdown-menu";
import { MoreHorizontal } from "lucide-react";
import { IconButton } from "./primitives";
import "./BlockMenu.css";

export type OverflowAction = {
  id: string;
  label: string;
  run: () => unknown;
  disabled?: boolean;
};

/**
 * H17 §1–2: a toolbar keeps one row on a phone — the main action stays a
 * button, the remaining actions live in this «⋯» menu.
 */
export function OverflowMenu({
  label,
  actions,
}: {
  label: string;
  actions: OverflowAction[];
}) {
  if (!actions.length) return null;
  return (
    <Menu.Root modal={false}>
      <Menu.Trigger asChild>
        <IconButton label={label} type="button" className="overflow-menu-trigger">
          <MoreHorizontal size={16} aria-hidden="true" />
        </IconButton>
      </Menu.Trigger>
      <Menu.Portal>
        <Menu.Content
          className="menu block-menu-content"
          align="end"
          sideOffset={4}
          collisionPadding={12}
          aria-label={label}
        >
          {actions.map((action) => (
            <Menu.Item
              key={action.id}
              className="menu-item"
              disabled={action.disabled}
              onSelect={() => void action.run()}
            >
              {action.label}
            </Menu.Item>
          ))}
        </Menu.Content>
      </Menu.Portal>
    </Menu.Root>
  );
}
