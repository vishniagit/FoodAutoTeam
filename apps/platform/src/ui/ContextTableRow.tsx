import {
  ContextMenu,
  ContextMenuButton,
  type ContextAction,
} from "./ContextMenu";
import type { ReactNode } from "react";
export function ContextTableRow({
  children,
  label,
  actions,
}: {
  children: ReactNode;
  label: string;
  actions: ContextAction[];
}) {
  return (
    <ContextMenu label={label} actions={actions}>
      <tr data-interaction-row>
        {children}
        <td>
          <ContextMenuButton />
        </td>
      </tr>
    </ContextMenu>
  );
}
