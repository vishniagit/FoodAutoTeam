import { f3 } from "../autopilot/f3-copy";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api } from "../../api/client";
import { result } from "../../shell/model";
import { Button, Card, EmptyState, Input } from "../../ui/primitives";
import { Dialog } from "../../ui/overlays";
import { Failure, State, Table } from "../../ui/Operations";
import { tt as t } from "./tools-copy";
import { ReorderList } from "../../ui/DragDrop";
const key = ["platform", "task-templates"];
const load = () => result(api.GET("/v3/tasks/tools/templates"));
type Template = Awaited<ReturnType<typeof load>>["items"][number];
export default function Templates() {
  const query = useQuery({ queryKey: key, queryFn: load });
  const [pick, setPick] = useState<{ item: Template; edit: boolean } | null>(
    null,
  );
  return (
    <Card title={t.templates} className="p16-table p16-templates">
      <State query={query} />
      {query.data && !query.data.items.length && (
        <EmptyState title={t.templates} reason={t.noMatches} />
      )}
      {query.data && !!query.data.items.length && (
        <Table
          label={t.templates}
          headings={[t.name, t.role, f3.workdays, t.actions]}
        >
          {query.data.items.map((r) => (
            <tr key={r.code}>
              <th scope="row">
                {r.title}
                <small>{r.steps.join(" → ")}</small>
              </th>
              <td>{r.role_name}</td>
              <td>
                {Number((r.business_minutes / r.minutes_per_day).toFixed(3))}
              </td>
              <td>
                <div className="row p16-wrap">
                  {r.can_create && (
                    <Button onClick={() => setPick({ item: r, edit: false })}>
                      {t.start}
                    </Button>
                  )}
                  {query.data.can_edit && (
                    <Button onClick={() => setPick({ item: r, edit: true })}>
                      {t.edit}
                    </Button>
                  )}
                </div>
              </td>
            </tr>
          ))}
        </Table>
      )}
      <Dialog
        description={t.actions}
        open={!!pick}
        onOpenChange={(v) => {
          if (!v) setPick(null);
        }}
        title={pick?.edit ? t.templateTitle : t.start}
      >
        {pick && (
          <Form
            key={pick.item.code + String(pick.edit)}
            item={pick.item}
            edit={pick.edit}
            close={() => setPick(null)}
          />
        )}
      </Dialog>
    </Card>
  );
}
function Form({
  item,
  edit,
  close,
}: {
  item: Template;
  edit: boolean;
  close: () => void;
}) {
  const client = useQueryClient(),
    [title, setTitle] = useState(item.title),
    [minutes, setMinutes] = useState(item.business_minutes),
    [steps, setSteps] = useState(item.steps.join("\n"));
  const save = useMutation({
    mutationFn: async () => {
      if (edit)
        return result(
          api.PUT("/v3/tasks/tools/templates/{code}", {
            params: { path: { code: item.code } },
            body: {
              title,
              steps: steps.split("\n"),
              business_minutes: minutes,
              version: item.version,
            },
          }),
        );
      return result(
        api.POST("/v3/tasks/tools/templates/{code}/create", {
          params: { path: { code: item.code } },
          body: { title, business_minutes: minutes, version: item.version },
        }),
      );
    },
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: key });
      void client.invalidateQueries({ queryKey: ["platform", "tasks"] });
      toast.success(edit ? t.saved : t.started);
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
        minLength={3}
        maxLength={200}
        required
        value={title}
        onChange={(e) => setTitle(e.target.value)}
      />
      <Input
        label={f3.workdays}
        type="number"
        min={1 / item.minutes_per_day}
        max={100000 / item.minutes_per_day}
        step="any"
        required
        value={Number((minutes / item.minutes_per_day).toFixed(4))}
        onChange={(e) =>
          setMinutes(
            Math.max(
              1,
              Math.round(Number(e.target.value) * item.minutes_per_day),
            ),
          )
        }
      />
      {edit ? (
        <div>
          <label>
            {t.steps}
            <textarea
              aria-label={t.steps}
              required
              value={steps}
              onChange={(e) => setSteps(e.target.value)}
            />
          </label>
          <ReorderList
            items={steps.split("\n")}
            label={t.steps}
            render={(s) => s}
            onChange={(next) => setSteps(next.join("\n"))}
            disabled={save.isPending}
          />
        </div>
      ) : (
        <ol>
          {item.steps.map((s, i) => (
            <li key={i}>{s}</li>
          ))}
        </ol>
      )}
      <Failure error={save.error} />
      <Button
        type="submit"
        disabled={save.isPending || title.trim().length < 3 || minutes < 1}
      >
        {edit ? t.save : t.start}
      </Button>
    </form>
  );
}
