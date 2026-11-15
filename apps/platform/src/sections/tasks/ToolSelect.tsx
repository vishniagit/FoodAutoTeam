import type { ComponentProps } from "react";
import { Select } from "../../ui/primitives";
/** Keep the visible field label alongside the shared accessible control. */
export function ToolSelect(props: ComponentProps<typeof Select>) {
  return (
    <div className="field">
      <span>{props.label}</span>
      <Select {...props} />
    </div>
  );
}
