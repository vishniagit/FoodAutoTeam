import { useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../api/client";
import type { components } from "../../api/schema";
import { ApiError, result, sessionKey, type Me } from "../../shell/model";
import { p24 as t } from "../../i18n/p24";
import { p3 } from "../../i18n/p3";
import { BulkBar, rangeSelection } from "../../ui/BulkBar";
import { Dialog } from "../../ui/overlays";
import { f3 } from "../autopilot/f3-copy";
import { moscowDate } from "./model";
import { Button, Select } from "../../ui/primitives";
import { undoToast } from "../../ui/UndoToast";
import { taskQuery, type Filters, type Task } from "./model";
import { tasksKey } from "./queries";
import { failure } from "../../ui/Operations";

type Patch = components["schemas"]["TaskPatch"];
export type Receipt = Pick<
  components["schemas"]["InteractionTaskResult"],
  "undo_id" | "undo_until"
>;
export async function writeTask(id: string, body: Patch) {
  return result(
    api.POST("/v3/interaction/tasks/{identity}", {
      params: { path: { identity: id } },
      body,
    }),
  );
}
export function useTaskInteractions() {
  const client = useQueryClient();
  const me = client.getQueryData<Me>(sessionKey);
  const people = useQuery({
    queryKey: ["platform", "team", "interaction-people"],
    enabled: !!me?.permissions.includes("team.write"),
    queryFn: () => result(api.GET("/v3/team/people")),
    staleTime: 60_000,
  });
  async function refresh() {
    await Promise.all(
      [tasksKey, ["platform", "team"], ["platform", "myday"]].map((queryKey) =>
        client.invalidateQueries({ queryKey }),
      ),
    );
  }
  async function undo(receipts: Receipt[]) {
    let failed = false;
    try {
      for (const receipt of receipts) {
        if (!receipt.undo_id) continue;
        try {
          await result(
            api.POST("/v3/interaction/undo-batches/{receipt_id}", {
              params: { path: { receipt_id: receipt.undo_id } },
            }),
          );
        } catch {
          failed = true;
        }
      }
    } finally {
      await refresh();
    }
    if (failed) throw new Error(t.undoFailed);
  }
  function offerUndo(receipts: Receipt[]) {
    const reversible = receipts.filter((r) => r.undo_id && r.undo_until);
    if (reversible.length)
      undoToast(
        () => undo(reversible),
        Math.min(...reversible.map((r) => Date.parse(r.undo_until!))),
      );
  }
  async function save(task: Task, patch: Omit<Patch, "version">) {
    // Only this object's cached fields are changed/rolled back; concurrent rows remain intact.
    await client.cancelQueries({ queryKey: tasksKey });
    function replace(value: unknown, replacement: Partial<Task>): unknown {
      if (!value || typeof value !== "object") return value;
      if (Array.isArray(value))
        return value.map((v) => replace(v, replacement));
      const obj = value as Record<string, unknown>;
      if (obj.id === task.id && "status" in obj)
        return { ...obj, ...replacement };
      return Object.fromEntries(
        Object.entries(obj).map(([key, v]) => [
          key,
          ["pages", "items", "columns"].includes(key)
            ? replace(v, replacement)
            : v,
        ]),
      );
    }
    const optimistic: Partial<Task> = {
      ...(patch.status ? { status: patch.status } : {}),
      ...("assignee_id" in patch ? { assignee_id: patch.assignee_id } : {}),
    };
    client.setQueriesData({ queryKey: tasksKey }, (v: unknown) =>
      replace(v, optimistic),
    );
    try {
      const receipt = await writeTask(task.id, {
        version: task.version,
        ...patch,
      });
      offerUndo([receipt]);
      return receipt;
    } catch (e) {
      client.setQueriesData({ queryKey: tasksKey }, (v: unknown) =>
        replace(v, task),
      );
      throw e;
    } finally {
      await refresh();
    }
  }
  function assignees(task: Task) {
    return [
      { value: "none", label: t.unassigned },
      ...(people.data?.items ?? [])
        .filter((p) => p.active && p.linked && p.roles.includes(task.role))
        .map((p) => ({ value: p.id, label: p.name })),
    ];
  }
  return { me, people, refresh, save, offerUndo, assignees };
}

export function useTaskSelection(items: Task[], scope: string) {
  const [state, set] = useState<{
    scope: string;
    ids: string[];
    snapshot: Task[];
  }>({ scope, ids: [], snapshot: [] });
  const anchor = useRef<string | undefined>(undefined);
  const active =
    state.scope === scope ? state : { scope, ids: [], snapshot: [] };
  function toggle(id: string, checked: boolean, shift: boolean) {
    const ids = rangeSelection(
      items.map((r) => r.id),
      active.ids,
      id,
      checked,
      anchor.current,
      shift,
    );
    anchor.current = id;
    set({
      scope,
      ids,
      snapshot: [
        ...items,
        ...active.snapshot.filter((old) => !items.some((r) => r.id === old.id)),
      ],
    });
  }
  return {
    ids: active.ids,
    items: active.ids
      .map(
        (id) =>
          items.find((r) => r.id === id) ??
          active.snapshot.find((r) => r.id === id),
      )
      .filter((r): r is Task => !!r),
    toggle,
    clear: () => set({ scope, ids: [], snapshot: [] }),
    select: (rows: Task[]) =>
      set({ scope, ids: rows.map((r) => r.id), snapshot: rows }),
  };
}
export function TaskBulkActions({
  selected,
  clear,
}: {
  selected: Task[];
  clear: () => void;
}) {
  const actions = useTaskInteractions();
  const [mode, setMode] = useState(""),
    [value, setValue] = useState("");
  const [busy, setBusy] = useState(false),
    [error, setError] = useState<unknown>(null);
  const teamWrite = actions.me?.permissions.includes("team.write");
  const statusOptions = [
    "open",
    "in_progress",
    "waiting",
    "done",
    "cancelled",
  ].filter((s) =>
    selected.every((task) =>
      task.allowed_transitions?.includes(s as Task["status"]),
    ),
  );
  const candidates = (actions.people.data?.items ?? []).filter(
    (p) =>
      p.active && p.linked && selected.every((r) => p.roles.includes(r.role)),
  );
  return (
    <>
      <BulkBar count={selected.length} clear={clear}>
        {teamWrite && (
          <Button
            onClick={() => {
              setValue("none");
              setMode("assign");
            }}
          >
            {t.assign}
          </Button>
        )}
        {!!statusOptions.length && (
          <Button
            onClick={() => {
              setValue(statusOptions[0]);
              setMode("status");
            }}
          >
            {t.status}
          </Button>
        )}
        {selected.every((r) => r.can_update) && (
          <Button
            onClick={() => {
              setValue(moscowDate(new Date().toISOString()));
              setMode("due");
            }}
          >
            {t.due}
          </Button>
        )}
      </BulkBar>
      <Dialog
        key={mode}
        open={!!mode}
        onOpenChange={(v) => {
          if (!v && !busy) {
            setMode("");
            setError(null);
          }
        }}
        title={mode === "assign" ? t.assign : mode === "due" ? t.due : t.status}
        description={f3.undoHint}
      >
        <fieldset disabled={busy}>
          {mode === "due" ? (
            <label>
              {t.due}
              <input
                aria-label={t.due}
                type="date"
                value={value}
                onChange={(e) => setValue(e.target.value)}
                required
              />
            </label>
          ) : (
            <Select
              label={t.target}
              value={value}
              onChange={setValue}
              options={
                mode === "assign"
                  ? [
                      { value: "none", label: t.unassigned },
                      ...candidates.map((p) => ({
                        value: p.id,
                        label: p.name,
                      })),
                    ]
                  : statusOptions.map((v) => ({
                      value: v,
                      label: p3.statuses[v as Task["status"]],
                    }))
              }
            />
          )}
        </fieldset>
        {!!error && (
          <p role="alert">
            {error instanceof ApiError ? failure(error) : t.failed}
          </p>
        )}
        <Button
          disabled={busy || !value}
          onClick={() => {
            setBusy(true);
            setError(null);
            void result(
              api.POST("/v3/interaction/task-batches", {
                body: {
                  items: selected.map((task) => ({
                    id: task.id,
                    version: task.version,
                    ...(mode === "assign"
                      ? { assignee_id: value === "none" ? null : value }
                      : mode === "due"
                        ? { due_on: value }
                        : { status: value as Task["status"] }),
                  })),
                },
              }),
            )
              .then((receipt) => {
                actions.offerUndo([receipt]);
                setMode("");
                clear();
              })
              .catch(setError)
              .finally(async () => {
                setBusy(false);
                await actions.refresh();
              });
          }}
        >
          {t.confirm}
        </Button>
      </Dialog>
    </>
  );
}
export function SelectAllTasks({
  filters,
  q,
  select,
  count,
}: {
  filters: Filters;
  q: string;
  select: (items: Task[]) => void;
  count: number;
}) {
  const [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  return (
    <>
      <Button
        disabled={busy || !count}
        onClick={() => {
          setBusy(true);
          setError("");
          void (async () => {
            const items: Task[] = [];
            let cursor: string | undefined;
            do {
              const page = await result(
                api.GET("/v3/tasks", {
                  params: {
                    query: { ...taskQuery(filters), q, cursor, limit: 200 },
                  },
                }),
              );
              items.push(...page.items);
              cursor = page.next_cursor ?? undefined;
              if (items.length > 10_000) throw new Error(t.tooMany);
            } while (cursor);
            select([...new Map(items.map((r) => [r.id, r])).values()]);
          })()
            .catch((e) =>
              setError(e instanceof ApiError ? failure(e) : e.message),
            )
            .finally(() => setBusy(false));
        }}
      >
        {busy ? t.working : `${t.all} (${count})`}
      </Button>
      {error && <p role="alert">{error}</p>}
    </>
  );
}
