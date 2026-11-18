import { useState } from "react";
import * as Popover from "@radix-ui/react-popover";
import { Command } from "cmdk";
import { Check, ChevronDown } from "lucide-react";
import { Button } from "./primitives";
import { msg } from "../i18n/ru";

export function SearchSelect({
  label,
  value,
  options,
  onChange,
  search,
  onSearch,
}: {
  label: string;
  value: string;
  options: { value: string; label: string }[];
  onChange: (value: string) => void;
  search: string;
  onSearch: (search: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const current = options.find((option) => option.value === value)?.label;
  return (
    <Popover.Root open={open} onOpenChange={setOpen}>
      <Popover.Trigger asChild>
        {/* F21 (V20 №14): the trigger never grows past its field; the full name is in the list and the tooltip. */}
        <Button
          className="search-select-trigger"
          aria-label={current ? `${label}: ${current}` : label}
          aria-expanded={open}
          title={current}
        >
          <span className="search-select-value">{current || label}</span>
          <ChevronDown size={16} aria-hidden="true" />
        </Button>
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Content className="popover search-select" sideOffset={8}>
          <Command shouldFilter={false} label={label}>
            <Command.Input
              aria-label={label}
              placeholder={msg("poisk")}
              value={search}
              onValueChange={onSearch}
            />
            <Command.List>
              <Command.Empty>{msg("nichego_ne_naideno")}</Command.Empty>
              {options.map((option) => (
                <Command.Item
                  key={option.value}
                  value={option.value}
                  onSelect={() => {
                    onChange(option.value);
                    setOpen(false);
                  }}
                >
                  {option.label}
                  {option.value === value && <Check size={16} />}
                </Command.Item>
              ))}
            </Command.List>
          </Command>
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  );
}
