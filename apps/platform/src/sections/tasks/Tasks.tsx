import { OverviewStrip } from "../../ui/primitives";
import { ExplainValue } from "../../explain/ExplainValue";
import { AttentionFilter } from "../../explain/AttentionFilter";
import { CustomTaskFields } from "./CustomTaskFields";
import TaskInspector from "./TaskInspector";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { type Me, type Prefs, type SearchItem } from "../../shell/model";
import { QueryState } from "../../shell/Screens";
import { Button, EmptyState, IconButton, Toolbar } from "../../ui/primitives";
import { Dialog } from "../../ui/overlays";
import { p3 as t } from "../../i18n/p3";
import { compactCopy as c } from "./copy";
import { defaultFilters, shiftMonth } from "./model";
import { nextTask, taskOverview } from "./compact-model";
import { TaskBulkActions } from "./interactions";
import { TaskStatusConfirm } from "./TaskRow";
import { QuickCreate } from "./QuickCreate";
import { t1 } from "./t1-copy";
import TaskTools from "./TaskTools";
import "./tasks.css";
import "./compact.css";
import { k10 } from "../automation/copy";
import { K10Failure } from "../automation/Failure";
import { useTasksScreen } from "./useTasksScreen";
import { renderTaskToolbar, renderTaskViewOptions } from "./TasksToolbar";
import { renderTaskTools } from "./TaskToolsPanel";
import { renderTaskViews } from "./TaskViews";

export default function Tasks({
  me,
  update,
  select,
  create,
  inspect,
}: {
  me: Me;
  update: (patch: Partial<Prefs>) => void;
  select: (item: SearchItem) => void;
  inspect: (item: SearchItem) => void;
  create: () => void;
}) {
  const view = useTasksScreen({ me, update, select, create, inspect });
  const {
    reduced, preset, customFields, onlyAttention, setOnlyAttention, panelId, fields, tools,
    setTools, help, setHelp, month, setMonth, filters, setGrouping, setTypeCode, types,
    stageMutation, selectedType, search, setSearch, setDragging, confirm, setConfirm, busy,
    setBusy, root, actions, filterOptions, calendar, filterCount, data, items,
    customValues, totalRequest, stageBoard, ordered, selection, set, navigate, close,
  } = view;
  const { working, reviewing, overdue } = taskOverview(items);
  if (tools)
    return (
      <div className="stack p3-tasks">
        <Button onClick={() => setTools(false)}>{t.list}</Button>
        <TaskTools />
      </div>
    );
  return (
    <CustomTaskFields.Provider
      value={{
        fields: customFields.data?.items ?? [],
        values: customValues.items,
        visible: fields,
      }}
    >
      <div
        className="p3-tasks p31-tasks"
        ref={root}
        onDragStartCapture={() => setDragging(true)}
        onDragEndCapture={() => setDragging(false)}
        data-fields={fields.join(" ")}
        data-reduced-motion={reduced}
      >
        {renderTaskToolbar(view)}
        {data.data && items.length > 0 && (
          <OverviewStrip label="Сводка по загруженным задачам" metrics={[
            { label: "Загружено задач", value: items.length, note: "из " + data.data.pages[0].total + " по фильтру" },
            { label: "В работе", value: working },
            { label: "На согласовании", value: reviewing },
            { label: "Просрочено", value: overdue, attention: overdue > 0 },
          ]} />
        )}
        {renderTaskViewOptions(view)}
        {me.permissions.includes("tasks.write") && (
          <QuickCreate
            me={me}
            people={filterOptions.data?.people ?? []}
            pending={filterOptions.isPending || filterOptions.isError}
          />
        )}
        {renderTaskTools(view)}
        <QueryState
          pending={data.isPending}
          error={data.error || filterOptions.error}
          retry={() => {
            void data.refetch();
            void filterOptions.refetch();
          }}
        />
        <AttentionFilter count={data.data?.pages[0]?.attention_total} only={onlyAttention}
          onChange={(only) => { selection.clear(); setOnlyAttention(only); }} />
        {filters.view === "kanban" &&
        selectedType?.stages.length &&
        !stageBoard ? (
          <Button onClick={() => setGrouping("stage")}>{k10.byStages}</Button>
        ) : null}
        <K10Failure error={stageMutation.error || types.error} />
        {calendar && (
          <Toolbar>
            <IconButton
              label={t.previous}
              onClick={() => setMonth(shiftMonth(month, -1))}
            >
              <ChevronLeft size={16} />
            </IconButton>
            <strong>
              {new Intl.DateTimeFormat("ru-RU", {
                month: "long",
                year: "numeric",
                timeZone: "UTC",
              }).format(new Date(month + "-01"))}
            </strong>
            <IconButton
              label={t.next}
              onClick={() => setMonth(shiftMonth(month, 1))}
            >
              <ChevronRight size={16} />
            </IconButton>
          </Toolbar>
        )}
        {data.data && !items.length && !["all", "team"].includes(preset) && (
          <p className="t1-empty-view" role="status">
            {t1.emptyView(c.views[preset as keyof typeof c.views] ?? preset)}{" "}
            <Button
              size="compact"
              onClick={() => {
                set({ ...defaultFilters, view: filters.view, scope: "team" });
                navigate({ view: "all", task: undefined });
              }}
            >
              {t1.showAll}
            </Button>
          </p>
        )}
        {renderTaskViews(view)}
        {data.data && !items.length && (
          <div>
            <EmptyState title={c.noMatch} reason={c.noMatchHint} />
            {(filterCount > 0 || !!search) && (
              <Button
                onClick={() => {
                  set(defaultFilters);
                  setTypeCode("");
                  setSearch("");
                }}
              >
                {t.reset}
              </Button>
            )}
          </div>
        )}
        {data.data && (
          <div className="row-between p31-pagination">
            <span className="muted small">
              {t.loaded}: {items.length} / <ExplainValue request={totalRequest}>{data.data.pages[0].total}</ExplainValue>
            </span>
            {data.hasNextPage && (
              <Button
                disabled={data.isFetchingNextPage}
                onClick={() => void data.fetchNextPage()}
              >
                {t.loadMore}
              </Button>
            )}
          </div>
        )}
        <TaskBulkActions selected={selection.items} clear={selection.clear} />
        <TaskInspector
          id={panelId}
          title={items.find((task) => task.id === panelId)?.title || t.tasks}
          close={close}
          select={select}
          actions={
            <>
              <IconButton
                label={c.previous}
                disabled={
                  !panelId || ordered[0]?.id === panelId || !ordered.length
                }
                onClick={() =>
                  navigate(
                    {
                      task: nextTask(
                        ordered.map((t) => t.id),
                        panelId,
                        -1,
                      ),
                    },
                    true,
                  )
                }
              >
                <ChevronLeft size={16} />
              </IconButton>
              <IconButton
                label={c.next}
                disabled={
                  !panelId || ordered.at(-1)?.id === panelId || !ordered.length
                }
                onClick={() =>
                  navigate(
                    {
                      task: nextTask(
                        ordered.map((t) => t.id),
                        panelId,
                        1,
                      ),
                    },
                    true,
                  )
                }
              >
                <ChevronRight size={16} />
              </IconButton>
            </>
          }
        />
        <TaskStatusConfirm
          value={confirm?.patch.status || undefined}
          close={() => {
            if (!busy) setConfirm(undefined);
          }}
          save={async () => {
            if (!confirm) return;
            setBusy(true);
            try {
              await actions.save(confirm.task, confirm.patch);
              setConfirm(undefined);
            } finally {
              setBusy(false);
            }
          }}
        />
        <Dialog
          open={help}
          onOpenChange={setHelp}
          title={c.help}
          description={c.quickHint}
        >
          <dl className="p24-shortcuts">
            {c.shortcuts.map(([key, label]) => (
              <div key={key}>
                <dt>
                  <kbd>{key}</kbd>
                </dt>
                <dd>{label}</dd>
              </div>
            ))}
          </dl>
        </Dialog>
      </div>
    </CustomTaskFields.Provider>
  );
}
