import { effectiveRoles } from "../../shell/model";
import { layoutCopy } from "../../experience/layout-copy";
import { ScreenLayout, ScreenBlock } from "../../experience/ScreenLayout";
import { Choice } from "./Choice";
import { ReorderList } from "../../ui/DragDrop";
import { ContextMenu, ContextMenuButton } from "../../ui/ContextMenu";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { components } from "../../api/schema";
import { api } from "../../api/client";
import { FieldHelp } from "../../help/FieldHelp";
import { fieldHelp } from "../../help/field-copy";
import { result, type Me, type SearchItem } from "../../shell/model";
import {
  Badge,
  Button,
  Card,
  EmptyState,
  Input,
  Select,
  Toolbar,
} from "../../ui/primitives";
import { Dialog } from "../../ui/overlays";
import {
  DateValue,
  Failure,
  State,
  record,
  rows,
  text,
  type Row,
} from "../../ui/Operations";
import PeriodPicker from "../../ui/PeriodPicker";
import { teamKey } from "./model";
import { t } from "./copy";

type ProcessInput = components["schemas"]["ProcessInput"];
type Step = ProcessInput["steps"][number];
const blank = (key: string, role: string): Step => ({
  key,
  title: "",
  role,
  days: 1,
  note: "",
  checklist: [],
  doc: "",
  result_required: false,
  result_label: "",
});

export default function Processes({
  me,
  select,
}: {
  me: Me;
  select: (item: SearchItem) => void;
}) {
  const query = useQuery({
    queryKey: [...teamKey, "processes"],
    queryFn: ({ signal }) => result(api.GET("/v3/team/processes", { signal })),
    staleTime: 60_000,
  });
  const maps = useQuery({
    queryKey: [...teamKey, "maps"],
    queryFn: ({ signal }) => result(api.GET("/v3/team/maps", { signal })),
    staleTime: 60_000,
  });
  const [editing, setEditing] = useState<Row | null>();
  const [mapId, setMapId] = useState<string>();
  const data = query.data?.data;
  const roles = Object.entries(record(data?.roles)).map(([value, label]) => ({
    value,
    label: text(label),
  }));
  return (
    <ScreenLayout page="team:processes">
      <>
      <Toolbar>
        <h2>{t.tabs.processes}</h2>
        <span className="grow" />
        {me.permissions.includes("team.write") && (
          <Button variant="primary" onClick={() => setEditing(null)}>
            {t.createProcess}
          </Button>
        )}
      </Toolbar>
      <State query={query} />
      {rows(data?.items).map((process) => (
          <ScreenBlock
            id={`details-${String(text(process.id)).replace(/[^a-zA-Z0-9_:-]/g, "_")}`}
            key={text(process.id)}
            title={layoutCopy.details}
          >
            <Card key={text(process.id)}>
          <div className="row-between">
            <h3>{text(process.title)}</h3>
            {me.permissions.includes("team.write") && (
              <Button onClick={() => setEditing(process)}>{t.edit}</Button>
            )}
            {!!process.can_launch && <RunLaunch process={process} />}
          </div>
          <p>{text(process.purpose, "")}</p>
          <p className="small muted">
            {text(process.owner_name)} · {text(process.trigger, "")}
          </p>
          <ol className="stack">
            {rows(process.steps).map((s) => (
              <li key={text(s.key)}>
                <strong>{text(s.title)}</strong>
                <p className="small muted">
                  {text(s.role_name)} · {text(s.days)}{" "}
                      {t.days.toLowerCase()}
                </p>
                {!!s.note && <p>{text(s.note)}</p>}
              </li>
            ))}
          </ol>
          <h3>{t.results}</h3>
          {[...rows(process.running), ...rows(process.finished)].map(
                (run) => (
            <div className="stack p13b-step" key={text(run.id)}>
              <strong>{text(run.title)}</strong>
              {run.state === "running" &&
                (process.can_launch ||
                  me.permissions.includes("team.write")) && (
                  <RunCancel run={run} />
                )}
              {rows(run.steps).map((step) => (
                <div key={text(step.key)}>
                  <span>
                    {text(step.title)} ·{" "}
                    {text(step.responsible_name, text(step.role_name))} ·{" "}
                    {text(step.status_name)}
                  </span>
                  {!!(step.task_id || step.can_record_result) && <div className="p13b-run-actions">
                    {!!step.task_id && (
                      <Button
                        variant="ghost"
                        onClick={() => select({
                          kind: "task",
                          id: text(step.task_id),
                          title: text(step.title),
                        })}
                      >
                        {t.task}
                      </Button>
                    )}
                    {!!step.can_record_result && <ResultForm run={run} step={step} />}
                  </div>}
                  {!!step.result && <p>{text(record(step.result).note)}</p>}
                </div>
              ))}
            </div>
                ),
              )}
              {!rows(process.running).length && !rows(process.finished).length && (
            <p className="muted">{t.noRuns}</p>
          )}
        </Card>
          </ScreenBlock>
        ))}
      {data && !rows(data.items).length && (
        <EmptyState title={t.noData} reason={t.noProcesses} />
      )}
        <ScreenBlock id="details-1" title={layoutCopy.details}>
          <Card>
        <h2>{t.maps}</h2>
        <State query={maps} />
        {rows(maps.data?.data.items).map((map) => (
          <Button key={text(map.id)} onClick={() => setMapId(text(map.id))}>
            {text(map.title)}
          </Button>
        ))}
        {maps.data && !rows(maps.data.data.items).length && (
          <p className="muted">{t.noMaps}</p>
        )}
      </Card>
        </ScreenBlock>
        {editing !== undefined && (
        <ProcessForm
          key={text(editing?.id, "new")}
          process={editing}
          roles={roles}
          close={() => setEditing(undefined)}
        />
      )}
      {mapId && (
        <MapDetail id={mapId} me={me} close={() => setMapId(undefined)} />
      )}
    </>
    </ScreenLayout>
  );
}

function ProcessForm({
  process,
  roles,
  close,
}: {
  process: Row | null;
  roles: { value: string; label: string }[];
  close: () => void;
}) {
  const role = roles[0]?.value ?? "head";
  const [form, setForm] = useState<ProcessInput>(() =>
    process
      ? {
          title: text(process.title),
          purpose: text(process.purpose, ""),
          trigger: text(process.trigger, ""),
          owner_role: text(process.owner_role),
          active: !!process.active,
          steps: rows(process.steps).map((s) => ({
            key: text(s.key),
            title: text(s.title),
            role: text(s.role),
            days: Number(s.days),
            note: text(s.note, ""),
            doc: text(s.doc, ""),
            checklist: Array.isArray(s.checklist)
              ? s.checklist.map((c) => text(c))
              : [],
            result_required: !!s.result_required,
            result_label: text(s.result_label, ""),
          })),
        }
      : {
          title: "",
          purpose: "",
          trigger: "",
          owner_role: role,
          active: true,
          steps: [blank("s1", role)],
        },
  );
  const client = useQueryClient();
  const mutation = useMutation({
    mutationFn: () =>
      process
        ? result(
            api.PUT("/v3/team/processes/{identity}", {
              params: { path: { identity: text(process.id) } },
              body: { ...form, version: Number(process.version) },
            }),
          )
        : result(api.POST("/v3/team/processes", { body: form })),
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: teamKey });
      close();
    },
  });
  const change = (index: number, patch: Partial<Step>) =>
    setForm({
      ...form,
      steps: form.steps.map((step, i) =>
        i === index ? { ...step, ...patch } : step,
      ),
    });
  return (
    <Dialog
      open
      onOpenChange={(open) => {
        if (!open && !mutation.isPending && window.confirm(t.leaveForm))
          close();
      }}
      title={process ? t.edit : t.createProcess}
      description={t.steps}
    >
      <form
        className="stack p13b-editor"
        onSubmit={(e) => {
          e.preventDefault();
          mutation.mutate();
        }}
      >
        <Input
          label={t.title}
          required
          minLength={3}
          maxLength={200}
          value={form.title}
          onChange={(e) => setForm({ ...form, title: e.target.value })}
        />
        <Input
          label={t.purpose}
          value={form.purpose}
          maxLength={2000}
          onChange={(e) => setForm({ ...form, purpose: e.target.value })}
        />
        <Input
          label={t.trigger}
          value={form.trigger}
          maxLength={500}
          onChange={(e) => setForm({ ...form, trigger: e.target.value })}
        />
        <Select
          label={t.ownerRole}
          value={form.owner_role}
          options={roles}
          onChange={(owner_role) => setForm({ ...form, owner_role })}
        />
        <Choice
          label={t.processActive}
          checked={form.active ?? true}
          onChange={(active) => setForm({ ...form, active })}
        />
        <ReorderList
          items={form.steps}
          label={t.steps}
          onChange={(steps) => setForm({ ...form, steps })}
          render={(step, index) => (
            <fieldset className="stack p13b-step" key={step.key}>
              <legend>
                {t.steps} · {index + 1}
              </legend>
              <Input
                label={t.title}
                required
                minLength={2}
                maxLength={150}
                value={step.title}
                onChange={(e) => change(index, { title: e.target.value })}
              />
              <Select
                label={t.responsible}
                value={step.role}
                options={roles}
                onChange={(role) => change(index, { role })}
              />
              <Input
                type="number"
                min={0}
                max={60}
                required
                label={t.days}
                labelAside={<FieldHelp title={t.days} text={fieldHelp.processStepDays} />}
                value={step.days}
                onChange={(e) =>
                  change(index, { days: Number(e.target.value) })
                }
              />
              <Input
                label={t.note}
                maxLength={2000}
                value={step.note}
                onChange={(e) => change(index, { note: e.target.value })}
              />
              <Choice
                label={t.resultRequired}
                checked={step.result_required}
                onChange={(result_required) =>
                  change(index, { result_required })
                }
              />
              <Input
                label={t.resultLabel}
                value={step.result_label}
                maxLength={200}
                onChange={(e) =>
                  change(index, { result_label: e.target.value })
                }
              />
              <Button
                type="button"
                disabled={form.steps.length === 1}
                onClick={() =>
                  setForm({
                    ...form,
                    steps: form.steps.filter((_, i) => i !== index),
                  })
                }
              >
                {t.remove}
              </Button>
            </fieldset>
          )}
        />
        <Button
          type="button"
          disabled={form.steps.length >= 30}
          onClick={() => {
            const next =
              Math.max(0, ...form.steps.map((s) => Number(s.key.slice(1)))) + 1;
            setForm({
              ...form,
              steps: [...form.steps, blank(`s${next}`, role)],
            });
          }}
        >
          {t.addStep}
        </Button>
        <Failure error={mutation.error} />
        <Button variant="primary" disabled={mutation.isPending}>
          {t.save}
        </Button>
        <Button
          type="button"
          disabled={mutation.isPending}
          onClick={() => {
            if (window.confirm(t.leaveForm)) close();
          }}
        >
          {t.cancel}
        </Button>
      </form>
    </Dialog>
  );
}

function RunLaunch({ process }: { process: Row }) {
  const [open, setOpen] = useState(false),
    [title, setTitle] = useState("");
  const [start, setStart] = useState(new Date().toISOString().slice(0, 10));
  const client = useQueryClient();
  const mutation = useMutation({
    mutationFn: () =>
      result(
        api.POST("/v3/team/processes/{identity}/runs", {
          params: { path: { identity: text(process.id) } },
          body: { version: Number(process.version), title, start_on: start },
        }),
      ),
    onSuccess: async () => {
      setOpen(false);
      await Promise.all([
        client.invalidateQueries({ queryKey: teamKey }),
        client.invalidateQueries({ queryKey: ["platform", "tasks"] }),
        client.invalidateQueries({ queryKey: ["platform", "myday"] }),
      ]);
    },
  });
  return (
    <>
      <Button onClick={() => setOpen(true)}>{t.launch}</Button>
      <Dialog
        open={open}
        onOpenChange={setOpen}
        title={t.launch}
        description={text(process.title)}
      >
        <form
          className="stack"
          onSubmit={(e) => {
            e.preventDefault();
            mutation.mutate();
          }}
        >
          <Input
            label={t.runTitle}
            minLength={3}
            maxLength={120}
            required
            value={title}
            onChange={(e) => setTitle(e.target.value)}
          />
          <PeriodPicker
            mode="date"
            label={t.startOn}
            value={start}
            onChange={setStart}
            required
          />
          <Failure error={mutation.error} />
          <Button disabled={mutation.isPending || !start}>{t.launch}</Button>
        </form>
      </Dialog>
    </>
  );
}

function RunCancel({ run }: { run: Row }) {
  const client = useQueryClient();
  const mutation = useMutation({
    mutationFn: () =>
      result(
        api.POST("/v3/team/process-runs/{identity}/cancel", {
          params: { path: { identity: text(run.id) } },
          body: { version: Number(run.version) },
        }),
      ),
    onSuccess: () =>
      Promise.all([
        client.invalidateQueries({ queryKey: teamKey }),
        client.invalidateQueries({ queryKey: ["platform", "tasks"] }),
        client.invalidateQueries({ queryKey: ["platform", "myday"] }),
      ]),
  });
  return (
    <>
      <ContextMenu label={text(run.title)} actions={[{
        id: "stop", label: t.stopRun, danger: true, confirm: true,
        disabled: mutation.isPending, run: () => mutation.mutate(),
      }]}>
        <div className="row" role="group" tabIndex={-1}><ContextMenuButton /></div>
      </ContextMenu>
      <Failure error={mutation.error} />
    </>
  );
}

function ResultForm({ run, step }: { run: Row; step: Row }) {
  const [open, setOpen] = useState(false),
    [note, setNote] = useState(""),
    [source, setSource] = useState(""),
    [observed, setObserved] = useState(new Date().toISOString().slice(0, 10));
  const [outcome, setOutcome] = useState<
    "confirmed" | "needs_review" | "not_confirmed"
  >("confirmed");
  const [key, setKey] = useState(() => crypto.randomUUID());
  const client = useQueryClient();
  const mutation = useMutation({
    mutationFn: () =>
      result(
        api.POST("/v3/team/process-runs/{identity}/steps/{step}/results", {
          params: { path: { identity: text(run.id), step: text(step.key) } },
          body: {
            version: Number(run.version),
            task_version: Number(step.task_version),
            idempotency_key: key,
            outcome,
            source_ref: source,
            note,
            observed_on: observed,
          },
        }),
      ),
    onSuccess: async () => {
      setOpen(false);
      setKey(crypto.randomUUID());
      await client.invalidateQueries({ queryKey: teamKey });
    },
  });
  return (
    <>
      <Button onClick={() => setOpen(true)}>{t.recordResult}</Button>
      <Dialog
        open={open}
        onOpenChange={setOpen}
        title={t.result}
        description={text(step.title)}
      >
        <form
          className="stack"
          onSubmit={(e) => {
            e.preventDefault();
            mutation.mutate();
          }}
        >
          <Select
            label={t.result}
            value={outcome}
            options={Object.entries(t.outcomes).map(([value, label]) => ({
              value,
              label,
            }))}
            onChange={(v) => setOutcome(v as typeof outcome)}
          />
          <Input
            label={t.evidence}
            required
            minLength={3}
            maxLength={1000}
            value={source}
            onChange={(e) => setSource(e.target.value)}
          />
          <Input
            label={t.resultNote}
            required
            minLength={3}
            maxLength={2000}
            value={note}
            onChange={(e) => setNote(e.target.value)}
          />
          <PeriodPicker
            mode="date"
            label={t.observed}
            value={observed}
            onChange={setObserved}
            required
          />
          <Failure error={mutation.error} />
          <Button disabled={mutation.isPending || !observed}>{t.save}</Button>
        </form>
      </Dialog>
    </>
  );
}

function MapDetail({
  id,
  me,
  close,
}: {
  id: string;
  me: Me;
  close: () => void;
}) {
  const query = useQuery({
    queryKey: [...teamKey, "map", id],
    queryFn: ({ signal }) =>
      result(
        api.GET("/v3/team/maps/{identity}", {
          params: { path: { identity: id } },
          signal,
        }),
      ),
  });
  const version = record(query.data?.data.version),
    map = record(query.data?.data.map);
  return (
    <Dialog
      open
      onOpenChange={(v) => {
        if (!v) close();
      }}
      title={text(map.title, t.maps)}
      description={t.steps}
    >
      <div className="stack p13b-editor">
        <State query={query} />
        {query.data && (
          <>
            {rows(record(version.normalized).nodes).map((node) => (
              <div key={text(node.id)}>
                <strong>{text(node.name, text(node.id))}</strong>
              </div>
            ))}
            <Raci
              key={`${id}:${text(version.number)}`}
              id={id}
              number={Number(version.number)}
              me={me}
            />
            {me.permissions.includes("automation.write") && (
              <MapRoles
                key={text(map.version)}
                id={id}
                map={map}
                version={version}
              />
            )}
          </>
        )}
      </div>
    </Dialog>
  );
}

function MapRoles({
  id,
  map,
  version,
}: {
  id: string;
  map: Row;
  version: Row;
}) {
  const [laneRoles, setLaneRoles] = useState(() => record(version.lane_roles));
  const [note, setNote] = useState("");
  const [key, setKey] = useState(() => crypto.randomUUID());
  const client = useQueryClient();
  const mutation = useMutation({
    mutationFn: () =>
      result(
        api.POST("/v3/team/maps/{identity}/versions", {
          params: { path: { identity: id } },
          body: {
            version: Number(map.version),
            source_note: note,
            idempotency_key: key,
            lane_roles: Object.fromEntries(
              Object.entries(laneRoles).map(([k, v]) => [k, text(v)]),
            ),
            mappings: rows(version.mappings).map((m) => ({
              node_id: text(m.node_id),
              task_type_code: text(m.task_type_code),
              prompt_family_id: m.prompt_family_id
                ? text(m.prompt_family_id)
                : null,
              note: text(m.note, ""),
            })),
          },
        }),
      ),
    onSuccess: async () => {
      setKey(crypto.randomUUID());
      await client.invalidateQueries({ queryKey: teamKey });
    },
  });
  const roles = useQuery({
    queryKey: [...teamKey, "map-roles", id],
    queryFn: () =>
      result(
        api.GET("/v3/team/maps/{identity}/versions/{number}/raci", {
          params: { path: { identity: id, number: Number(version.number) } },
        }),
      ),
  });
  return (
    <form
      className="stack"
      onSubmit={(e) => {
        e.preventDefault();
        mutation.mutate();
      }}
    >
      {rows(record(version.normalized).lanes).map((lane) => (
        <Select
          key={text(lane.id)}
          label={text(lane.name, t.responsible)}
          value={text(laneRoles[text(lane.id)], "none")}
          options={[
            { value: "none", label: t.noRole },
            ...rows(roles.data?.data.roles).map((r) => ({
              value: text(r.code),
              label: text(r.name),
            })),
          ]}
          onChange={(value) => {
            const next = { ...laneRoles };
            if (value === "none") delete next[text(lane.id)];
            else next[text(lane.id)] = value;
            setLaneRoles(next);
          }}
        />
      ))}
      <Input
        label={t.mapNote}
        required
        minLength={3}
        maxLength={2000}
        value={note}
        onChange={(e) => setNote(e.target.value)}
      />
      <Failure error={mutation.error} />
      <Button disabled={mutation.isPending}>{t.save}</Button>
    </form>
  );
}

function Raci({ id, number, me }: { id: string; number: number; me: Me }) {
  const query = useQuery({
    queryKey: [...teamKey, "raci", id, number],
    queryFn: () =>
      result(
        api.GET("/v3/team/maps/{identity}/versions/{number}/raci", {
          params: { path: { identity: id, number } },
        }),
      ),
  });
  const [edits, setEdits] = useState<
    Record<string, { R: string[]; A: string | null; C: string[]; I: string[] }>
  >({});
  const [note, setNote] = useState(""),
    [effective, setEffective] = useState(new Date().toISOString().slice(0, 10));
  const [key, setKey] = useState(() => crypto.randomUUID());
  const client = useQueryClient();
  const entries = rows(query.data?.data.current_entries);
  const assignment = (entry: Row) =>
    edits[text(record(entry.node).id)] ?? {
      R: (record(entry.roles).R as string[]) ?? [],
      A: record(entry.roles).A ? text(record(entry.roles).A) : null,
      C: (record(entry.roles).C as string[]) ?? [],
      I: (record(entry.roles).I as string[]) ?? [],
    };
  const mutation = useMutation({
    mutationFn: () =>
      result(
        api.POST("/v3/team/maps/{identity}/versions/{number}/raci", {
          params: { path: { identity: id, number } },
          body: {
            revision: Number(query.data?.data.raci_revision),
            map_head_version: Number(query.data?.data.map_head_version),
            source_hash: text(query.data?.data.source_hash),
            effective_on: effective,
            source_note: note,
            idempotency_key: key,
            assignments: entries.map((e) => ({
              node_id: text(record(e.node).id),
              ...assignment(e),
            })),
          },
        }),
      ),
    onSuccess: async () => {
      setEdits({});
      setKey(crypto.randomUUID());
      await client.invalidateQueries({ queryKey: teamKey });
    },
  });
  const canWrite =
    me.permissions.includes("automation.write") &&
    effectiveRoles(me).some((r) => r === "head" || r === "admin");
  const options = rows(query.data?.data.roles).map((r) => ({
    value: text(r.code),
    label: text(r.name),
  }));
  return (
    <section className="stack">
      <h3>{t.raci}</h3>
      <State query={query} />
      <form
        className="stack"
        onSubmit={(e) => {
          e.preventDefault();
          mutation.mutate();
        }}
      >
        {entries.map((e) => {
          const node = record(e.node),
            value = assignment(e),
            nodeId = text(node.id);
          return (
            <fieldset
              key={nodeId}
              className="stack p13b-step"
              disabled={!canWrite}
            >
              <legend>{text(node.name, nodeId)}</legend>
              <Select
                label={t.accountable}
                value={value.A ?? "none"}
                options={[{ value: "none", label: t.noRole }, ...options]}
                onChange={(v) =>
                  canWrite &&
                  setEdits({
                    ...edits,
                    [nodeId]: { ...value, A: v === "none" ? null : v },
                  })
                }
              />
              {(["R", "C", "I"] as const).map((kind) => (
                <fieldset key={kind}>
                  <legend>
                    {kind === "R"
                      ? t.responsible
                      : kind === "C"
                        ? t.consulted
                        : t.informed}
                  </legend>
                  {options.map((role) => (
                    <Choice
                      key={role.value}
                      label={role.label}
                      checked={value[kind].includes(role.value)}
                      onChange={(checked) =>
                        canWrite &&
                        setEdits({
                          ...edits,
                          [nodeId]: {
                            ...value,
                            [kind]: checked
                              ? [...value[kind], role.value]
                              : value[kind].filter((v) => v !== role.value),
                          },
                        })
                      }
                    />
                  ))}
                </fieldset>
              ))}
            </fieldset>
          );
        })}
        {canWrite && (
          <>
            <Input
              label={t.mapSource}
              value={note}
              required
              minLength={3}
              maxLength={2000}
              onChange={(e) => setNote(e.target.value)}
            />
            <PeriodPicker
              label={t.observed}
              mode="date"
              value={effective}
              onChange={setEffective}
              required
            />
            <Button disabled={mutation.isPending || !effective}>
              {t.save}
            </Button>
          </>
        )}
        <Failure error={mutation.error} />
      </form>
      {!!query.data?.data.raci_revision && (
        <Badge>
          {t.revision} {text(query.data.data.raci_revision)}
        </Badge>
      )}
      <DateValue value={query.data?.data.effective_on} />
    </section>
  );
}
