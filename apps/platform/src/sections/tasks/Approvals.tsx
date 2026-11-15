import { ToolSelect as Select } from "./ToolSelect";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../api/client";
import { result } from "../../shell/model";
import { Button, Card, EmptyState, Input } from "../../ui/primitives";
import { Dialog, Tabs } from "../../ui/overlays";
import { DateValue, Failure, State } from "../../ui/Operations";
import { tt as t } from "./tools-copy";
import "./task-tools.css";
const key = ["platform", "approvals"];
const load = (scope: "waiting" | "mine") =>
  result(
    api.GET("/v3/tasks/tools/approvals", { params: { query: { scope } } }),
  );
type Approval = Awaited<ReturnType<typeof load>>["items"][number];
export default function Approvals() {
  const [scope, setScope] = useState<"waiting" | "mine">("waiting"),
    [pick, setPick] = useState<Approval | null>(null),
    [creating, setCreating] = useState(false);
  const query = useQuery({
    queryKey: [...key, scope],
    queryFn: () => load(scope),
    staleTime: 15_000,
  });
  return (
    <Card
      title={t.approvals}
      aside={
        query.data?.can_create && (
          <Button onClick={() => setCreating(true)}>{t.newRequest}</Button>
        )
      }
    >
      <Tabs
        value={scope}
        onChange={(v) => setScope(v as typeof scope)}
        items={[
          { value: "waiting", label: t.waiting },
          { value: "mine", label: t.mine },
        ]}
      />
      <State query={query} />
      {query.data &&
        (query.data.items.length ? (
          <ul className="task-list">
            {query.data.items.map((r) => (
              <li key={r.id}>
                <strong>{r.title}</strong>
                <p>
                  {t.status}:{" "}
                  {t.statuses[r.effective_status] ?? r.effective_status} ·{" "}
                  <DateValue value={r.created_at} />
                </p>
                {r.description && <p>{r.description}</p>}
                {r.decisions.map((d, i) => (
                  <p key={i}>{String(d.comment ?? "")}</p>
                ))}
                {r.can_decide && (
                  <Button onClick={() => setPick(r)}>{t.decide}</Button>
                )}
              </li>
            ))}
          </ul>
        ) : (
          <EmptyState
            title={scope === "waiting" ? t.waiting : t.mine}
            reason={t.noMatches}
          />
        ))}
      <Dialog
        description={t.actions}
        open={!!pick}
        onOpenChange={(v) => {
          if (!v) setPick(null);
        }}
        title={t.decide}
      >
        {pick && (
          <Decision key={pick.id} item={pick} close={() => setPick(null)} />
        )}
      </Dialog>
      <Dialog
        description={t.actions}
        open={creating}
        onOpenChange={setCreating}
        title={t.newRequest}
      >
        {creating && query.data && (
          <NewRequest
            routes={query.data.routes}
            close={() => setCreating(false)}
          />
        )}
      </Dialog>
    </Card>
  );
}
function Decision({ item, close }: { item: Approval; close: () => void }) {
  const client = useQueryClient(),
    [decision, setDecision] = useState<"approve" | "reject" | "return">(
      "approve",
    ),
    [comment, setComment] = useState(""),
    [role, setRole] = useState("");
  const save = useMutation({
    mutationFn: () =>
      result(
        api.POST("/v3/tasks/tools/approvals/{identity}/decision", {
          params: { path: { identity: item.id } },
          body: {
            decision,
            comment,
            version: item.version,
            role: role || null,
          },
        }),
      ),
    onSuccess: () => {
      for (const queryKey of [
        key,
        ["platform", "notifications"],
        ["platform", "myday"],
      ])
        void client.invalidateQueries({ queryKey });
      close();
    },
  });
  return (
    <form
      className="stack p16-form"
      onSubmit={(e) => {
        e.preventDefault();
        save.mutate();
      }}
    >
      <p>{item.title}</p>
      <Select
        label={t.decide}
        value={decision}
        onChange={(v) => setDecision(v as typeof decision)}
        options={[
          { value: "approve", label: t.approve },
          { value: "reject", label: t.reject },
          { value: "return", label: t.return },
        ]}
      />
      {item.pending_roles.length > 1 && (
        <Select
          label={t.role}
          value={role || "auto"}
          onChange={(v) => setRole(v === "auto" ? "" : v)}
          options={[
            { value: "auto", label: t.auto },
            ...item.pending_roles.map((r) => ({ value: r, label: r })),
          ]}
        />
      )}
      <Input
        label={t.comment}
        required={decision !== "approve"}
        maxLength={2000}
        value={comment}
        onChange={(e) => setComment(e.target.value)}
      />
      <Failure error={save.error} />
      <Button
        variant="primary"
        type="submit"
        disabled={save.isPending || (decision !== "approve" && !comment.trim())}
      >
        {t[decision]}
      </Button>
    </form>
  );
}
function NewRequest({
  routes,
  close,
}: {
  routes: Awaited<ReturnType<typeof load>>["routes"];
  close: () => void;
}) {
  const client = useQueryClient(),
    [title, setTitle] = useState(""),
    [description, setDescription] = useState(""),
    [route, setRoute] = useState(routes[0]?.id ?? "");
  const save = useMutation({
    mutationFn: () =>
      result(
        api.POST("/v3/tasks/tools/approvals", {
          body: {
            title,
            description,
            template_id: route,
            object_type: "proposal",
          },
        }),
      ),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: key });
      close();
    },
  });
  return (
    <form
      className="stack p16-form"
      onSubmit={(e) => {
        e.preventDefault();
        save.mutate();
      }}
    >
      <Input
        label={t.name}
        required
        minLength={3}
        maxLength={200}
        value={title}
        onChange={(e) => setTitle(e.target.value)}
      />
      <Input
        label={t.description}
        maxLength={4000}
        value={description}
        onChange={(e) => setDescription(e.target.value)}
      />
      <Select
        label={t.route}
        value={route}
        onChange={setRoute}
        options={routes.map((r) => ({ value: r.id, label: r.name }))}
      />
      <Failure error={save.error} />
      <Button
        type="submit"
        disabled={save.isPending || !route || title.trim().length < 3}
      >
        {t.newRequest}
      </Button>
    </form>
  );
}
