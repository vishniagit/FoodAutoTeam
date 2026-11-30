import { SidePanel } from "../../ui/SidePanel";
import { v6 } from "../../i18n/v6";
import { Button, Select } from "../../ui/primitives";
import { p3 as t } from "../../i18n/p3";
import { compactCopy as c } from "./copy";
import { defaultFilters, type Filters } from "./model";
import { SelectAllTasks } from "./interactions";
import AssignOverdue from "./AssignOverdue";
import { k10 } from "../automation/copy";
import { useTasksScreen } from "./useTasksScreen";

export function renderTaskTools({
  advanced,
  setAdvanced,
  filters,
  typeCode,
  setTypeCode,
  types,
  filterOptions,
  query,
  data,
  ordered,
  selection,
  set,
}: Pick<ReturnType<typeof useTasksScreen>,
  "advanced" | "setAdvanced" | "filters" | "typeCode" | "setTypeCode" | "types" | "filterOptions" | "query" | "data" | "ordered" | "selection" | "set"
>) {
  return (
    <SidePanel
      open={advanced}
      close={() => setAdvanced(false)}
      title={c.filters}
      description={c.noMatchHint}
      className="task-filters"
      footer={
        <Button variant="primary" onClick={() => setAdvanced(false)}>
          {v6.apply}
        </Button>
      }
    >
      <div className="stack">
        <AssignOverdue />
        <Select
          label={k10.type}
          value={typeCode || "any"}
          onChange={(code) => setTypeCode(code === "any" ? "" : code)}
          options={[
            { value: "any", label: k10.allTypes },
            ...(types.data?.items ?? []).map((type) => ({
              value: type.code,
              label: type.name,
            })),
          ]}
        />
        <Select
          label={t.assignee}
          value={filters.assignee_id || "any"}
          onChange={(value) =>
            set({ assignee_id: value === "any" ? "" : value })
          }
          options={[
            { value: "any", label: t.allAssignees },
            ...(filterOptions.data?.assignees ?? []),
          ]}
        />
        <Select
          label={t.type}
          value={filters.source || "any"}
          onChange={(value) =>
            set({ source: value === "any" ? "" : value })
          }
          options={[
            { value: "any", label: t.allTypes },
            ...(filterOptions.data?.sources ?? []),
          ]}
        />
        <Select
          label={t.status}
          value={filters.status}
          onChange={(status) =>
            set({ status: status as Filters["status"] })
          }
          options={[
            { value: "active", label: t.active },
            { value: "all", label: t.all },
            ...Object.entries(t.statuses).map(([value, label]) => ({
              value,
              label,
            })),
          ]}
        />
        <Button
          onClick={() => set({ overdue: !filters.overdue })}
          aria-pressed={filters.overdue}
        >
          {t.overdue}
        </Button>
        <Button
          onClick={() => {
            set(defaultFilters);
            setTypeCode("");
          }}
        >
          {t.reset}
        </Button>
        <Button
          disabled={!ordered.length}
          onClick={() => selection.select(ordered)}
        >
          {c.selected}
        </Button>
        {!typeCode && (
          <SelectAllTasks
            query={query}
            select={selection.select}
            count={data.data?.pages[0].total ?? 0}
          />
        )}
      </div>
    </SidePanel>
  );
}
