import { effectiveRoles } from "../shell/model";
import { useEffect, useRef, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import { result, type Me } from "../shell/model";
import { Dialog } from "./overlays";
import { Button, Input, Select } from "./primitives";
import { p24 as t } from "../i18n/p24";
import { hasProduct, productTransfer } from "./DragDrop";
type ObjectTask = { title: string; href: string; sku?: string };
export function requestObjectTask(object: ObjectTask) {
  window.dispatchEvent(
    new CustomEvent("platform:object-task", { detail: object }),
  );
}
export function InteractionHost({
  me,
  go,
}: {
  me: Me;
  go: (path: string) => void;
}) {
  const client = useQueryClient();
  const [object, setObject] = useState<ObjectTask>(),
    [title, setTitle] = useState(""),
    [due, setDue] = useState(""),
    [role, setRole] = useState(
      effectiveRoles(me).includes("designer") && !me.permissions.includes("team.write")
        ? "designer"
        : "marketplace_manager",
    );
  const created = useRef<{ id: string; version: number } | undefined>(
    undefined,
  );
  useEffect(() => {
    function request(e: Event) {
      const value = (e as CustomEvent<ObjectTask>).detail;
      if (
        !me.permissions.includes("tasks.write") ||
        !value?.title ||
        !value.href.startsWith("/") ||
        value.href.startsWith("//")
      )
        return;
      created.current = undefined;
      setObject(value);
      setTitle(value.title.slice(0, 200));
    }
    window.addEventListener("platform:object-task", request);
    return () => window.removeEventListener("platform:object-task", request);
  }, [me]);
  useEffect(() => {
    function target(e: DragEvent) {
      const node =
        e.target instanceof Element
          ? e.target.closest<HTMLAnchorElement>("a[href]")
          : null;
      const href = node?.getAttribute("href");
      return href === "/factory" || href === "/editor" ? href : null;
    }
    function over(e: DragEvent) {
      if (target(e) && hasProduct(e.dataTransfer)) e.preventDefault();
    }
    function drop(e: DragEvent) {
      const path = target(e),
        id = productTransfer(e.dataTransfer);
      if (path && id) {
        e.preventDefault();
        go(`${path}?sku=${encodeURIComponent(id)}`);
      }
    }
    document.addEventListener("dragover", over);
    document.addEventListener("drop", drop);
    return () => {
      document.removeEventListener("dragover", over);
      document.removeEventListener("drop", drop);
    };
  }, [go]);
  const create = useMutation({
    mutationFn: async () => {
      const task =
        created.current ??
        (await result(
          api.POST("/v3/tasks", {
            body: {
              title,
              due_on: due,
              role,
              sku_id: object?.sku,
              priority: "normal",
            },
          }),
        ));
      created.current = task;
      // The task's product link is authoritative. Other references remain a readable link.
      if (object)
        await result(
          api.POST("/v3/tasks/{identity}/comments", {
            params: { path: { identity: task.id } },
            body: {
              version: task.version,
              text: new URL(object.href, location.origin).href,
            },
          }),
        );
      return task;
    },
    onSuccess: () => {
      setObject(undefined);
      for (const section of ["tasks", "myday", "search"])
        void client.invalidateQueries({ queryKey: ["platform", section] });
    },
  });
  return (
    <Dialog
      open={!!object}
      onOpenChange={(v) => {
        if (!v && !create.isPending) {
          setObject(undefined);
          create.reset();
        }
      }}
      title={t.task}
      description={object?.title ?? t.task}
    >
      <form
        className="stack"
        onSubmit={(e) => {
          e.preventDefault();
          create.mutate();
        }}
      >
        <fieldset
          className="stack"
          disabled={create.isPending || !!created.current}
        >
          <Input
            label={t.task}
            minLength={3}
            maxLength={200}
            value={title}
            required
            onChange={(e) => setTitle(e.target.value)}
          />
          <Input
            label={t.due}
            type="date"
            value={due}
            required
            onChange={(e) => setDue(e.target.value)}
          />
          <Select
            label={t.assign}
            value={role}
            onChange={setRole}
            options={Object.entries(me.available_roles)
              .filter(
                ([role]) =>
                  me.permissions.includes("team.write") ||
                  effectiveRoles(me).includes(role),
              )
              .map(([value, label]) => ({
                value,
                label,
              }))}
          />
        </fieldset>
        {create.error && (
          <p role="alert">{created.current ? t.taskLinkFailed : t.failed}</p>
        )}
        {created.current && (
          <Button asChild>
            <a href={`/tasks/${encodeURIComponent(created.current.id)}`}>
              {t.open}
            </a>
          </Button>
        )}
        <Button type="submit" disabled={create.isPending}>
          {created.current ? t.retry : t.confirm}
        </Button>
      </form>
    </Dialog>
  );
}
