import { FieldHelp } from "../help/FieldHelp";
import { fieldHelp } from "../help/field-copy";
import { effectiveRoles } from "./model";
import { announceTaskCreated } from "../sections/tasks/created";
import { useCompanyTypes, typeDefaults } from "../sections/automation/data";
import { k10 } from "../sections/automation/copy";
import { readFilters } from "../sections/tasks/queries";
import { v6 } from "../i18n/v6";
import { Suspense, useState, type FormEvent } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import { shell as s } from "../i18n/shell";
import { Button, Input, Select, Skeleton } from "../ui/primitives";
import { Dialog } from "../ui/overlays";
import { QueryState } from "./Screens";
import { result, type Me, type SearchItem } from "./model";
import { PeriodPicker } from "./WorkspaceRoutes";

export function CreateTask({
  context,
  open,
  close,
  me,
  created,
}: {
  context?: { sku_id: string; title: string };
  open: boolean;
  close: () => void;
  me: Me;
  created: (item: SearchItem) => void;
}) {
  const [due, setDue] = useState("");
  const types = useCompanyTypes(false, open);
  const [typeCode, setTypeCode] = useState(""),
    [priority, setPriority] = useState<"normal" | "high">("normal");
  const [assignee, setAssignee] = useState("self"),
    [role, setRole] = useState(effectiveRoles(me)[0]);
  const people = useQuery({
    queryKey: ["platform", "tasks", "filters"],
    queryFn: readFilters,
    enabled: open,
  });
  const client = useQueryClient();
  const [pending, setPending] = useState(false),
    [error, setError] = useState("");
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    setPending(true);
    setError("");
    try {
      const task = await result(
        api.POST("/v3/tasks", {
          body: {
            title: String(fields.get("title")),
            ...(context ? { sku_id: context.sku_id } : {}),
            due_on: due || null,
            role,
            assignee_id:
              assignee === "self"
                ? (people.data?.people?.find((p) => p.is_self)?.id ?? null)
                : assignee === "none"
                  ? null
                  : assignee,
            priority,
            type_code: typeCode || null,
          },
        }),
      );
      created({ kind: "task", id: task.id, title: task.title });
      await announceTaskCreated(client, task);
    } catch {
      setError(s.failed);
    } finally {
      setPending(false);
    }
  }
  return (
    <Dialog
      open={open}
      onOpenChange={(value) => {
        if (!value) close();
      }}
      title={s.createTask}
      description={s.tasks}
    >
      <form className="live-form" onSubmit={(event) => void submit(event)}>
        <Input
          name="title"
          defaultValue={context?.title}
          label={s.taskTitle}
          labelAside={<FieldHelp title={s.taskTitle} text={fieldHelp.taskResult} />}
          required
          minLength={3}
          maxLength={200}
        />
        <Select
          label={k10.type}
          labelAside={<FieldHelp title={k10.type} text={fieldHelp.taskType} />}
          value={typeCode || "none"}
          disabled={!types.data || pending}
          options={[
            { value: "none", label: k10.noType },
            ...(types.data?.items ?? [])
              .filter(
                (type) =>
                  me.permissions.includes("team.write") ||
                  effectiveRoles(me).includes(type.role),
              )
              .map((type) => ({ value: type.code, label: type.name })),
          ]}
          onChange={(value) => {
            const type = types.data?.items.find((type) => type.code === value);
            const defaults = typeDefaults(type);
            setTypeCode(type?.code ?? "");
            setRole(defaults.role || effectiveRoles(me)[0]);
            setPriority(defaults.priority);
            setDue(defaults.due_on);
            setAssignee("none");
          }}
        />
        <Suspense fallback={<Skeleton rows={3} />}>
          <PeriodPicker
            mode="date"
            name="due_on"
            label={s.due}
            value={due}
            onChange={setDue}
          />
        </Suspense>
        <Select
          label={v6.assignee}
          value={assignee}
          onChange={setAssignee}
          options={[
            { value: "self", label: v6.mine },
            { value: "none", label: v6.nobody },
            ...(people.data?.people
              ?.filter((p) => !p.is_self)
              .map((p) => ({ value: p.id, label: p.name })) ?? []),
          ]}
        />
        <Select
          label={v6.role}
          value={role}
          onChange={setRole}
          options={(me.permissions.includes("team.write")
            ? Object.keys(me.available_roles)
            : effectiveRoles(me)
          ).map((value) => ({
            value,
            label: me.available_roles[value] || value,
          }))}
        />
        <Select
          label={k10.priority}
          value={priority}
          onChange={(value) => setPriority(value as "normal" | "high")}
          options={Object.entries(k10.priorities).map(([value, label]) => ({
            value,
            label,
          }))}
        />
        <QueryState
          pending={types.isPending}
          error={types.error}
          retry={() => void types.refetch()}
        />
        <QueryState
          pending={people.isPending}
          error={people.error}
          retry={() => void people.refetch()}
        />
        {error && <p role="alert">{error}</p>}
        <Button
          type="submit"
          variant="primary"
          disabled={pending || people.isPending || people.isError}
        >
          {s.create}
        </Button>
      </form>
    </Dialog>
  );
}
