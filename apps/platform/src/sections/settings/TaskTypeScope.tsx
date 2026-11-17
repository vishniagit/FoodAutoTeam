import { Select } from "../../ui/primitives";
import { k10 as t } from "../automation/copy";
import { useCompanyTypes } from "../automation/data";
import { State } from "../../ui/Operations";

/** Small extension for the Q9 task-fields tab. Empty scope means every task. */
export function TaskTypeScope({
  value,
  change,
  disabled,
}: {
  value: string;
  change: (scope: string) => void;
  disabled?: boolean;
}) {
  const types = useCompanyTypes(true);
  return (
    <>
      <Select
        label={t.scope}
        value={value || "all"}
        disabled={disabled || !types.data}
        onChange={(v) => change(v === "all" ? "" : v)}
        options={[
          { value: "all", label: t.allTasks },
          ...(types.data?.items ?? [])
            .filter((type) => type.active || type.code === value)
            .map((type) => ({
              value: type.code,
              label: type.name,
            })),
        ]}
      />
      <State query={types} />
    </>
  );
}
export function useTaskScopeLabel(enabled = true) {
  const types = useCompanyTypes(true, enabled);
  return (scope?: string | null) =>
    !scope
      ? t.allTasks
      : (types.data?.items.find((type) => type.code === scope)?.name ??
        t.hidden);
}
