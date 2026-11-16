import * as Dropdown from "@radix-ui/react-select";
import { Check, ChevronDown } from "lucide-react";
import type { ComponentProps } from "react";
import type { Select } from "../../ui/primitives";
/** Report catalogues and period rules need a menu constrained to the viewport. */
export default function ReportSelect({
  label,
  value,
  onChange,
  options,
}: ComponentProps<typeof Select>) {
  return (
    <Dropdown.Root value={value} onValueChange={onChange}>
      <Dropdown.Trigger
        className="select"
        aria-label={label}
        title={options.find((option) => option.value === value)?.label}
      >
        <Dropdown.Value />
        <Dropdown.Icon>
          <ChevronDown size={14} />
        </Dropdown.Icon>
      </Dropdown.Trigger>
      <Dropdown.Portal>
        <Dropdown.Content
          className="select-content r3-select-content"
          position="popper"
          sideOffset={5}
          collisionPadding={12}
        >
          <Dropdown.Viewport>
            {options.map((option) => (
              <Dropdown.Item
                className="select-item"
                key={option.value}
                value={option.value}
              >
                <Dropdown.ItemText>{option.label}</Dropdown.ItemText>
                <Dropdown.ItemIndicator>
                  <Check size={14} />
                </Dropdown.ItemIndicator>
              </Dropdown.Item>
            ))}
          </Dropdown.Viewport>
        </Dropdown.Content>
      </Dropdown.Portal>
    </Dropdown.Root>
  );
}
