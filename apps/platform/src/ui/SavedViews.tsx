import { effectiveRoles } from "../shell/model";
import "./customization.css";
import { useEffect, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useScreenAddress, useScreenActive } from "../experience/address";
import { useRouter } from "@tanstack/react-router";
import { api } from "../api/client";
import { sessionKey, type Me } from "../shell/model";
import { q9 as t } from "../i18n/q9";
import { Button, Input, Checkbox } from "./primitives";
import { Dialog, Menu } from "./overlays";
import {
  customizationKey,
  customizationResult,
  readViews,
  registryPermissions,
  stableState,
  type Registry,
  type SavedView,
  type ViewState,
} from "./customization-api";
import {
  flushTablePreferences,
  updateRegistryPreferences,
} from "./table-preferences";
import { tableDefaults } from "./table-settings";
import { toast } from "sonner";

const migrations = new WeakMap<object, Map<string, Promise<void>>>();
/** A failed/partial import resumes by its source key, including after a reload. */
export async function migrateLegacyViews(
  me: Me,
  registry: Registry,
  mark: () => Promise<void>,
) {
  if (
    (me.prefs.views_migrated as Record<string, boolean> | undefined)?.[registry]
  )
    return;
  const legacyColumns = [
    "select",
    "name",
    "revenue",
    "change",
    "trend",
    "channels",
    "stock",
    "status",
    "actions",
  ];
  const legacy =
    registry === "products"
      ? (me.prefs.products.views ?? []).map((view, i) => ({
          name: view.name,
          state: {
            filters: view.filters,
            columns: view.columns,
            layout: me.prefs.products.layout,
            tables: {
              "products.registry": {
                ...tableDefaults(),
                visible: Object.fromEntries(
                  legacyColumns.map((id) => [
                    id,
                    [
                      "select",
                      "name",
                      "actions",
                      ...(view.columns ?? legacyColumns),
                    ].includes(id),
                  ]),
                ),
                order: ["select", "name", ...(view.columns ?? []), "actions"],
              },
            },
          },
          key: `products:${i}:${view.name}`,
        }))
      : registry === "tasks"
        ? [
            {
              name: t.legacyTasks,
              state: {
                filters: me.prefs.tasks,
                preset: me.prefs.tasks.scope === "mine" ? "mine" : "all",
                sort: me.prefs.task_sort,
                fields: me.prefs.task_fields,
                grouping: "due",
              },
              key: "tasks:scope",
            },
          ]
        : [];
  const existing = (await readViews(registry)).items;
  for (const entry of legacy) {
    if (existing.some((v) => v.state._legacy === entry.key)) continue;
    await customizationResult(
      api.POST("/v3/views", {
        body: {
          registry,
          name: entry.name,
          shared: false,
          state: { ...entry.state, _legacy: entry.key },
        },
      }),
    );
  }
  await mark();
}
export function SavedViews({
  me,
  registry,
  state,
  defaults,
  onChange,
  tableIds = [],
}: {
  me: Me;
  registry: Registry;
  state: ViewState;
  defaults: ViewState;
  onChange: (state: ViewState) => void;
  tableIds?: string[];
}) {
  const client = useQueryClient(),
    router = useRouter({ warn: false });
  const defaultDensity = useRef(me.prefs.density);
  const address = useScreenAddress(),
    active = useScreenActive();
  const queryKey = [
    ...customizationKey,
    me.tenant_id,
    me.id,
    "views",
    registry,
  ];
  const allowed = me.permissions.includes(registryPermissions[registry]);
  const query = useQuery({
    queryKey,
    queryFn: () => readViews(registry),
    enabled: allowed,
  });
  const [selected, setSelected] = useState(""),
    [dialog, setDialog] = useState<"create" | "rename" | "delete" | null>(null),
    [name, setName] = useState(""),
    [shared, setShared] = useState(false),
    [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  const canShare =
    effectiveRoles(me).some((r) => ["head", "admin"].includes(r)) &&
    me.permissions.includes("automation.write");
  const chosen = query.data?.items.find((v) => v.id === selected);
  const viewTables = (me.prefs.registry_tables ?? {}) as Record<
    string,
    unknown
  >;
  const capture = (): ViewState => ({
    ...state,
    tables: Object.fromEntries(
      tableIds.map((id) => [id, me.prefs.tables?.[id] ?? tableDefaults()]),
    ),
    tableStates: Object.fromEntries(
      tableIds.map((id) => [id, viewTables[id] ?? {}]),
    ),
    density: me.prefs.density,
  });
  const current = capture();
  const [baseline, setBaseline] = useState<string | null>(null);
  const changed =
    !!chosen &&
    stableState(current) !== (baseline ?? stableState(chosen.state));
  const latest = useRef({ onChange, defaults, me });
  latest.current = { onChange, defaults, me };
  function apply(view?: SavedView) {
    const next = view?.state ?? latest.current.defaults;
    latest.current.onChange(next);
    const pref =
      client.getQueryData<Me>(sessionKey)?.prefs ?? latest.current.me.prefs;
    updateRegistryPreferences(client, {
      tables: {
        ...pref.tables,
        ...Object.fromEntries(
          tableIds.map((id) => [
            id,
            (next.tables as Me["prefs"]["tables"] | undefined)?.[id] ??
              tableDefaults(),
          ]),
        ),
      },
      registry_tables: {
        ...((pref.registry_tables as object) ?? {}),
        ...Object.fromEntries(
          tableIds.map((id) => [
            id,
            (next.tableStates as Record<string, unknown> | undefined)?.[id] ??
              {},
          ]),
        ),
      },
      density: (next.density ??
        defaultDensity.current) as Me["prefs"]["density"],
    } as Partial<Me["prefs"]>);
    setSelected(view?.id ?? "");
    // State is normalized by the registry on the next render.
    setBaseline(null);
    pendingBaseline.current = view?.id ?? "";
  }
  const pendingBaseline = useRef<string | null>(null);
  const fingerprint = stableState(current);
  useEffect(() => {
    if (
      pendingBaseline.current !== null &&
      pendingBaseline.current === selected
    ) {
      setBaseline(fingerprint);
      pendingBaseline.current = null;
    }
  }, [selected, fingerprint]);
  const linked =
    new URL(address, "https://platform.invalid").searchParams.get("view") ?? "";
  const appliedLink = useRef<string | null>(null);
  const applyRef = useRef(apply);
  applyRef.current = apply;
  useEffect(() => {
    if (!active || appliedLink.current === linked) return;
    if (
      !linked ||
      (registry === "tasks" &&
        [
          "all",
          "mine",
          "inbox",
          "today",
          "team",
          "upcoming",
          "undated",
          "approvals_mine",
          "approvals_sent",
        ].includes(linked))
    ) { appliedLink.current = linked; return; }
    if (!allowed) {
      if (linked) {
        applyRef.current();
        setError(t.unavailable);
        appliedLink.current = linked;
      }
      return;
    }
    if (!query.data) return;
    appliedLink.current = linked;
    const view = query.data.items.find((v) => v.id === linked);
    applyRef.current(view);
    if (!view) setError(t.unavailable);
  }, [linked, query.data, active, registry, allowed]);
  useEffect(() => {
    if (!["products", "tasks"].includes(registry)) return;
    const key = `${me.tenant_id}:${me.id}:${registry}`;
    let running = migrations.get(client);
    if (!running) {
      running = new Map();
      migrations.set(client, running);
    }
    if (!running.has(key)) {
      const job = migrateLegacyViews(me, registry, async () => {
        const current = client.getQueryData<Me>(sessionKey) ?? me;
        const prefs = {
          ...current.prefs,
          views_migrated: {
            ...((current.prefs.views_migrated as object) ?? {}),
            [registry]: true,
          },
        };
        await customizationResult(api.PUT("/v3/me/prefs", { body: prefs }));
        client.setQueryData(sessionKey, { ...current, prefs });
      })
        .then(() => client.invalidateQueries({ queryKey }))
        .catch((e: Error) => {
          running!.delete(key);
          setError(e.message);
        });
      running.set(key, job);
    }
    // Import is scoped to the signed-in owner, never to changes of the current view.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [client, me.id, me.tenant_id, registry]);
  function choose(view?: SavedView) {
    setError("");
    apply(view);
    const url = new URL(address, location.origin);
    if (view) url.searchParams.set("view", view.id);
    else url.searchParams.delete("view");
    appliedLink.current = view?.id ?? "";
    router?.history.replace(
      url.pathname + url.search,
      router.history.location.state,
    );
  }
  async function perform(action: () => Promise<unknown>) {
    setBusy(true);
    setError("");
    try {
      await action();
      await client.invalidateQueries({ queryKey });
      setDialog(null);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  const patch = (body: {
    state?: ViewState;
    name?: string;
    shared?: boolean;
  }) =>
    customizationResult<SavedView>(
      api.PATCH("/v3/views/{identity}", {
        params: { path: { identity: chosen!.id } },
        body: { version: chosen!.version, ...body },
      }),
    );
  return (
    <div className="q9-saved-views">
      <Menu
        modal={false}
        contentClassName="q9-views-menu"
        trigger={
          <Button
            size="compact"
            disabled={busy || query.isPending || !allowed}
            aria-label={`${t.views}: ${chosen?.name ?? t.all}${changed ? ` · ${t.changed}` : ""}`}
            title={!allowed ? t.viewsNoAccess : (chosen?.name ?? t.all)}
          >
            {/* «Вид: …» so the control reads as a saved view, not a filter */}
            {`${t.viewShort}: ${chosen?.name ?? t.all}`}
            {changed ? ` · ${t.changed}` : ""}
          </Button>
        }
        items={[
          { label: t.all, action: () => choose() },
          ...(query.data?.items ?? []).map((v) => ({
            id: v.id,
            label: `${v.shared ? t.team : t.mine} · ${v.name}`,
            action: () => choose(v),
          })),
          {
            label: t.saveAs,
            action: () => {
              setName("");
              setShared(false);
              setDialog("create");
            },
          },
          {
            label: t.save,
            disabled: !chosen?.can_edit || !changed,
            action: () =>
              void perform(async () => {
                await flushTablePreferences(client);
                const view = await patch({ state: current });
                setBaseline(stableState(current));
                client.setQueryData(
                  queryKey,
                  (old: { items: SavedView[] }) => ({
                    items: old.items.map((v) => (v.id === view.id ? view : v)),
                  }),
                );
              }),
          },
          {
            label: t.rename,
            disabled: !chosen?.can_edit,
            action: () => {
              setName(chosen!.name);
              setDialog("rename");
            },
          },
          ...(canShare
            ? [
                {
                  label: chosen?.shared ? t.personal : t.share,
                  disabled: !chosen?.can_edit,
                  action: () =>
                    void perform(() => patch({ shared: !chosen!.shared })),
                },
              ]
            : []),
          {
            label: t.copy,
            disabled: !chosen,
            action: () =>
              void perform(async () => {
                const url = new URL(address, location.origin);
                url.searchParams.set("view", chosen!.id);
                await navigator.clipboard.writeText(url.href);
                toast.success(t.copied);
              }),
          },
          {
            label: t.remove,
            disabled: !chosen?.can_edit,
            action: () => setDialog("delete"),
          },
        ]}
      />
      {(error || query.error) && (
        <span className="small" role="alert">
          {error || query.error?.message}
        </span>
      )}
      <Dialog
        open={!!dialog}
        onOpenChange={(open) => !open && setDialog(null)}
        title={
          dialog === "delete"
            ? t.confirmDelete
            : dialog === "rename"
              ? t.rename
              : t.saveAs
        }
        description={t.viewHelp}
      >
        <form
          className="stack"
          onSubmit={(e) => {
            e.preventDefault();
            void perform(async () => {
              if (dialog === "delete") {
                await customizationResult(
                  api.DELETE("/v3/views/{identity}", {
                    params: {
                      path: { identity: chosen!.id },
                      query: { version: chosen!.version },
                    },
                  }),
                );
                choose();
              } else if (dialog === "rename")
                await patch({ name: name.trim() });
              else {
                await flushTablePreferences(client);
                const view = await customizationResult<SavedView>(
                  api.POST("/v3/views", {
                    body: {
                      registry,
                      name: name.trim(),
                      state: current,
                      shared,
                    },
                  }),
                );
                client.setQueryData(
                  queryKey,
                  (old: { items: SavedView[] }) => ({
                    items: [...(old?.items ?? []), view],
                  }),
                );
                choose(view);
              }
            });
          }}
        >
          {dialog !== "delete" && (
            <Input
              label={t.name}
              value={name}
              required
              maxLength={80}
              onChange={(e) => setName(e.target.value)}
            />
          )}
          {dialog === "create" && canShare && (
            <label className="row">
              <Checkbox label={t.team} checked={shared} onChange={setShared} />
              {t.team}
            </label>
          )}
          {error && <p role="alert">{error}</p>}
          <Button
            type="submit"
            disabled={busy || (dialog !== "delete" && !name.trim())}
          >
            {dialog === "delete" ? t.remove : t.save}
          </Button>
        </form>
      </Dialog>
    </div>
  );
}
