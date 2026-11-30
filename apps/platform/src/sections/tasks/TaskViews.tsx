import { ak3 } from "../../i18n/ak3";
import { localDate } from "../new-products/committee/model";
import { v6 } from "../../i18n/v6";
import { ChevronDown, Plus } from "lucide-react";
import { IconButton } from "../../ui/primitives";
import { p3 as t } from "../../i18n/p3";
import { monthDays } from "./model";
import { dueDay } from "./compact-model";
import { TaskRow } from "./TaskRow";
import { RuleGroup } from "./RuleGroup";
import { t1 } from "./t1-copy";
import { taskDrag } from "../../ui/DragDrop";
import { TaskChips } from "./TaskChips";
import { k10 } from "../automation/copy";
import { useTasksScreen } from "./useTasksScreen";

export function renderTaskViews({
  me,
  select,
  create,
  month,
  filters,
  collapsed,
  setCollapsed,
  focused,
  setFocused,
  calendar,
  data,
  meetings,
  items,
  stageBoard,
  effectiveGroup,
  groups,
  rules,
  ruleIds,
  expandedDays,
  setExpandedDays,
  selection,
  open,
  drop,
}: Pick<ReturnType<typeof useTasksScreen>,
  "me" | "select" | "create" | "month" | "filters" | "collapsed" | "setCollapsed" | "focused" | "setFocused" | "calendar" | "data" | "meetings" | "items" | "stageBoard" | "effectiveGroup" | "groups" | "rules" | "ruleIds" | "expandedDays" | "setExpandedDays" | "selection" | "open" | "drop"
>) {
  return (
    data.data &&
      (calendar ? (
        <div className="p3-calendar">
          {monthDays(month).map((day) => {
            const tasks = items.filter((task) => dueDay(task) === day);
            const events = meetings.filter(event => localDate(event.starts_at, event.timezone).startsWith(day));
            const expanded = expandedDays.includes(day);
            return (
              <section
                className="p3-calendar-day"
                style={
                  day.endsWith("-01")
                    ? {
                        gridColumnStart:
                          ((new Date(month + "-01T12:00:00Z").getUTCDay() +
                            6) %
                            7) +
                          1,
                      }
                    : undefined
                }
                key={day}
                aria-label={day}
                onDragOver={(e) => e.preventDefault()}
                onDrop={(e) => drop(e, day, "due")}
              >
                <h3>
                  {day.slice(8)} ·{" "}
                  {new Intl.DateTimeFormat("ru-RU", {
                    weekday: "short",
                    timeZone: "UTC",
                  }).format(new Date(day + "T12:00:00Z"))}
                </h3>
                {events.map(event => {
                  const time = (value: string) => localDate(value, event.timezone).slice(11);
                  const status = ak3.state[event.status as keyof typeof ak3.state] ?? event.status;
                  return <a key={event.id} href={event.href} className="t1-calendar-chip t1-calendar-meeting">
                    <strong>Комитет</strong>
                    <span>{time(event.starts_at)}–{time(event.ends_at)}</span>
                    <small title={event.timezone}>{status} · {event.timezone === "Europe/Moscow" ? "МСК" : event.timezone}</small>
                  </a>;
                })}
                {(expanded ? tasks : tasks.slice(0, 3)).map((task) => (
                  <button
                    key={task.id}
                    className="t1-calendar-chip"
                    data-priority={task.priority}
                    title={task.title}
                    draggable={task.can_update}
                    onDragStart={(e) => taskDrag(e, task)}
                    onClick={() => open(task)}
                  >
                    <span className="t1-calendar-chip-text">{task.title}</span>
                  </button>
                ))}
                {!expanded && tasks.length > 3 && (
                  <button
                    className="t1-calendar-more"
                    aria-label={`${t1.moreDays}: ${day}`}
                    onClick={() => setExpandedDays([...expandedDays, day])}
                  >
                    {v6.moreTasks(tasks.length - 3)}
                  </button>
                )}
              </section>
            );
          })}
        </div>
      ) : (
        <div
          className={filters.view === "kanban" ? "p31-board" : "p31-list"}
          role="group"
          aria-label={t.tasks}
        >
          {rules.map((group) => (
            <RuleGroup
              key={group.key}
              name={group.key}
              tasks={group.items}
              open={open}
              select={select}
            />
          ))}
          {groups.map((originalGroup) => {
            const group = {
              ...originalGroup,
              items: originalGroup.items.filter(
                (task) => !ruleIds.has(task.id),
              ),
            };
            if (!group.items.length && filters.view === "list") return null;
            const kind = stageBoard
                ? "stage"
                : filters.view === "kanban"
                  ? "status"
                  : effectiveGroup,
              collapseKey = `${kind}:${group.key}`,
              folded = collapsed.includes(collapseKey);
            const heading = kind !== "none" && (
              <button
                className="p31-group-heading"
                aria-expanded={!folded}
                onClick={() =>
                  setCollapsed(
                    folded
                      ? collapsed.filter((k) => k !== collapseKey)
                      : [...collapsed, collapseKey],
                  )
                }
              >
                <ChevronDown size={14} className={folded ? "p31-folded" : ""} />
                <span className="p31-group-name">{group.label || k10.noStage}</span>
                <span className="muted">{group.items.length}</span>
              </button>
            );
            return (
              <section
                key={group.key}
                className="p31-group"
                data-group={group.key}
                aria-label={group.label || k10.noStage}
                onDragOver={(e) => {
                  if (["status", "assignee", "due", "stage"].includes(kind))
                    e.preventDefault();
                }}
                onDrop={(e) => drop(e, group.key, kind)}
              >
                {filters.view === "kanban" ? (
                  <div className="p31-board-heading">
                    {heading}
                    {me.permissions.includes("tasks.write") && (
                      <IconButton label={`${v6.add}: ${group.label}`} className="v6-board-add" onClick={create}>
                        <Plus size={14} />
                      </IconButton>
                    )}
                  </div>
                ) : heading}
                {!folded &&
                  group.items.map((task) =>
                    filters.view === "kanban" ? (
                      <div className="p31-board-card" key={task.id}>
                        <TaskRow
                          task={task}
                          select={select}
                          inspect={() => open(task)}
                          selectionMode={selection.ids.length > 0}
                          checked={selection.ids.includes(task.id)}
                          toggle={(v, shift) =>
                            selection.toggle(task.id, v, shift)
                          }
                          focused={focused === task.id}
                          onFocus={() => setFocused(task.id)}
                        />
                        <TaskChips task={task} />
                      </div>
                    ) : (
                      <TaskRow
                        key={task.id}
                        assign={() => open(task, "assign")}
                        task={task}
                        select={select}
                        inspect={() => open(task)}
                        selectionMode={selection.ids.length > 0}
                        checked={selection.ids.includes(task.id)}
                        toggle={(v, shift) =>
                          selection.toggle(task.id, v, shift)
                        }
                        focused={focused === task.id}
                        onFocus={() => setFocused(task.id)}
                      />
                    ),
                  )}
              </section>
            );
          })}
        </div>
      ))
  );
}
