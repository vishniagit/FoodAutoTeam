import { SavedViews } from "../../ui/SavedViews";
import { CustomFieldFilters } from "../../ui/CustomFields";
import { copy3 } from "../../i18n/iteration3";
import { v6 } from "../../i18n/v6";
import { Ellipsis } from "lucide-react";
import { type Prefs } from "../../shell/model";
import { Button, IconButton, NavIcon, Select } from "../../ui/primitives";
import { Tabs, Popover } from "../../ui/overlays";
import { ExportButton } from "../../ui/WorkbookExport";
import { p3 as t } from "../../i18n/p3";
import { compactCopy as c } from "./copy";
import { tt } from "./tools-copy";
import { defaultFilters, type Filters } from "./model";
import { type Grouping, type TaskView } from "./compact-model";
import { t1 } from "./t1-copy";
import { k10 } from "../automation/copy";
import { useTasksScreen } from "./useTasksScreen";

export function renderTaskToolbar({
  me,
  update,
  create,
  setSavedPreset,
  preset,
  customFields,
  customPrefs,
  viewOptions,
  setViewOptions,
  sort,
  fields,
  setTools,
  advanced,
  setAdvanced,
  filters,
  setFilters,
  grouping,
  setGrouping,
  setCollapsed,
  typeCode,
  setTypeCode,
  search,
  setSearch,
  filterCount,
  customValues,
  set,
  navigate,
  exportTasks,
}: Pick<ReturnType<typeof useTasksScreen>,
  "me" | "update" | "create" | "setSavedPreset" | "preset" | "customFields" | "customPrefs" | "viewOptions" | "setViewOptions" | "sort" | "fields" | "setTools" | "advanced" | "setAdvanced" | "filters" | "setFilters" | "grouping" | "setGrouping" | "setCollapsed" | "typeCode" | "setTypeCode" | "search" | "setSearch" | "filterCount" | "customValues" | "set" | "navigate" | "exportTasks"
>) {
  return (
    <div className="v6-task-toolbar">
      <div className="v6-task-layout">
        <span className="muted small">{c.layout}</span>
        <Tabs
          label={c.layout}
          value={filters.view}
          onChange={(value) => set({ view: value as Filters["view"] })}
          items={[
            { value: "list", label: t.list, icon: <NavIcon id="list" size={16} /> },
            { value: "kanban", label: t1.board, icon: <NavIcon id="kanban" size={16} /> },
            { value: "calendar", label: t.calendar, icon: <NavIcon id="calendar" size={16} /> },
          ]}
        />
      </div>
      <div className="v6-task-views" role="group" aria-label={t1.savedView}>
        {(
          [
            "inbox",
            "mine",
            "today",
            "upcoming",
            "all",
            "approvals_mine",
          ] as const
        ).map((view) => (
          <button
            key={view}
            aria-pressed={preset === view}
            onClick={() => {
              set({
                ...defaultFilters,
                view: filters.view,
                scope: ["mine", "inbox"].includes(view) ? "mine" : "team",
              });
              setSearch("");
              setTypeCode("");
              setSavedPreset(null);
              navigate({ view, task: undefined });
            }}
          >
            {view === "approvals_mine" ? v6.approvals : c.views[view]}
          </button>
        ))}
      </div>
      <div className="v6-task-actions">
        {viewOptions && <SavedViews
          me={me}
          registry="tasks"
          tableIds={["tasks.registry"]}
          state={{
            filters,
            preset,
            search,
            sort,
            fields,
            grouping,
            typeCode,
          }}
          defaults={{
            filters: defaultFilters,
            preset: "all",
            search: "",
            sort: "priority",
            fields: ["labels", "product", "due", "assignee"],
            grouping: "due",
            typeCode: "",
          }}
          onChange={(state) => {
            setFilters((state.filters ?? defaultFilters) as Filters);
            setSavedPreset((state.preset ?? "all") as TaskView);
            setSearch(String(state.search ?? ""));
            setGrouping((state.grouping ?? "due") as Grouping);
            setTypeCode(String(state.typeCode ?? ""));
            setCollapsed([]);
            update({
              tasks: (state.filters ?? defaultFilters) as Filters,
              task_sort: state.sort ?? "priority",
              task_fields: state.fields ?? [
                "labels",
                "product",
                "due",
                "assignee",
              ],
            } as Partial<Prefs>);
          }}
        />}
        <CustomFieldFilters
          fields={customFields.data?.items ?? []}
          filters={customPrefs.state.customFilters ?? []}
          serverFiltered
          change={(customFilters) => customPrefs.save({ customFilters })}
        />
        {(customFields.error || customValues.error) && (
          <span role="alert">
            {(customFields.error || customValues.error)?.message}
          </span>
        )}
        <input
          type="search"
          className="input v6-task-search"
          aria-label={c.search}
          placeholder={c.search}
          value={search}
          onChange={(event) => setSearch(event.target.value)}
        />
        <Button
          variant="ghost"
          aria-expanded={advanced}
          onClick={() => setAdvanced(!advanced)}
        >
          {c.filters}
          {filterCount > 0 ? ` · ${filterCount}` : ""}
        </Button>
        <Button
          variant="ghost"
          aria-expanded={viewOptions}
          onClick={() => setViewOptions(!viewOptions)}
        >
          {c.layoutOptions}
        </Button>
        {me.permissions.includes("tasks.write") && (
          <Button variant="primary" onClick={create}>
            <NavIcon id="plus" size={16} />
            {v6.newTask}
          </Button>
        )}
        <Popover
          title={c.more}
          trigger={
            <IconButton label={c.more}>
              <Ellipsis size={16} />
            </IconButton>
          }
        >
          <Button variant="ghost" onClick={() => setTools(true)}>
            {t1.settings}
          </Button>
          <ExportButton
            run={exportTasks}
            label={tt.export}
            disabled={!!typeCode}
          />
          {!!typeCode && <p className="muted">{k10.exportHint}</p>}
        </Popover>
      </div>
    </div>
  );
}

export function renderTaskViewOptions({
  me,
  update,
  customFields,
  viewOptions,
  sort,
  fields,
  filters,
  grouping,
  setGrouping,
  selectedType,
  stageBoard,
}: Pick<ReturnType<typeof useTasksScreen>,
  "me" | "update" | "customFields" | "viewOptions" | "sort" | "fields" | "filters" | "grouping" | "setGrouping" | "selectedType" | "stageBoard"
>) {
  return (
    viewOptions && (
      <div className="v6-task-view-options">
        <Select
          label={c.group}
          value={grouping === "stage" && !stageBoard ? "status" : grouping}
          onChange={(value) => setGrouping(value as Grouping)}
          options={[
            ...Object.entries(c.groups).map(([value, label]) => ({
              value,
              label,
            })),
            ...(filters.view === "kanban" && selectedType?.stages.length
              ? [{ value: "stage", label: k10.byStages }]
              : []),
          ]}
        />
        <Select
          label={v6.sort}
          value={sort}
          onChange={(value) => update({ task_sort: value })}
          options={[
            { value: "priority", label: v6.sorts.priority },
            { value: "due", label: v6.sorts.due },
            { value: "newest", label: v6.sorts.created },
          ]}
        />
        <Select
          label={v6.fields}
          value="fields"
          onChange={(value) =>
            update({
              task_fields: fields.includes(value)
                ? fields.filter((f) => f !== value)
                : [...fields, value],
            })
          }
          options={[
            { value: "fields", label: v6.fields },
            ...(customFields.data?.items ?? []).map((field) => ({
              value: `cf_${field.key}`,
              label: `${fields.includes(`cf_${field.key}`) ? "✓ " : ""}${field.label}`,
            })),
            ...(["labels", "product", "due", "assignee"] as const).map(
              (value) => ({
                value,
                label: `${fields.includes(value) ? "✓ " : ""}${v6[value]}`,
              }),
            ),
          ]}
        />
        <Select
          label={copy3.density}
          value={me.prefs.density || "comfort"}
          onChange={(density) =>
            update({ density: density as Prefs["density"] })
          }
          options={[
            { value: "compact", label: copy3.densities.compact },
            { value: "comfort", label: copy3.densities.comfort },
            { value: "spacious", label: copy3.densities.spacious },
          ]}
        />
      </div>
    )
  );
}
