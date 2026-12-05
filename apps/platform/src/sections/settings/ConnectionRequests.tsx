import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "../../api/client";
import type { components } from "../../api/schema";
import { DrillLink } from "../../experience/Navigation";
import { p12 } from "../../i18n/p12";
import { result, type Me } from "../../shell/model";
import { DateValue, Failure } from "../../ui/Operations";
import { Button, Select } from "../../ui/primitives";
import { connections as c } from "./connections-copy";

type Owner = components["schemas"]["ConnectionOwner"];
type Stream = components["schemas"]["Stream"];

const integrationsKey = ["platform", "settings", "integrations"] as const;

export function ConnectionOwner({
  owner,
  canWrite,
}: {
  owner: Owner;
  canWrite: boolean;
}) {
  const [employee, select] = useState(owner.selected_id ?? "");
  const client = useQueryClient();
  const save = useMutation({
    mutationFn: () =>
      result(
        api.PUT("/v3/settings/integrations/owner", {
          body: { version: owner.version, employee_id: employee || null },
        }),
      ),
    onSuccess: () => client.invalidateQueries({ queryKey: integrationsKey }),
  });
  return (
    <div className="stack">
      <p>{owner.employee ? c.ownerName(owner.employee.name) : c.missing}</p>
      {canWrite && (
        <form
          className="row p12-wrap"
          onSubmit={(event) => {
            event.preventDefault();
            save.mutate();
          }}
        >
          <Select
            label={c.owner}
            hint={c.ownerHelp}
            value={employee}
            options={[
              { value: "", label: c.default },
              ...owner.options.map((person) => ({
                value: person.id,
                label: person.name,
              })),
            ]}
            onChange={select}
          />
          <Button
            type="submit"
            disabled={employee === (owner.selected_id ?? "") || save.isPending}
          >
            {p12.save}
          </Button>
        </form>
      )}
      <Failure error={save.error} />
    </div>
  );
}

export function RequestConnection({
  stream,
  owner,
  me,
}: {
  stream: Stream;
  owner: Owner | null | undefined;
  me: Me;
}) {
  const client = useQueryClient();
  const request = useMutation({
    mutationFn: () =>
      result(
        api.POST("/v3/settings/integrations/streams/{identity}/request", {
          params: { path: { identity: stream.id! } },
        }),
      ),
    onSuccess: () => client.invalidateQueries({ queryKey: integrationsKey }),
  });
  const existing = stream.connection_request;
  if (!stream.id || !stream.connection_need) return null;
  return (
    <div className="stack p18-connection-request">
      <p>{c.needs[stream.connection_need]}</p>
      <p>{owner?.employee ? c.ownerName(owner.employee.name) : c.missing}</p>
      {stream.connection_hint && (
        <p className="muted">{stream.connection_hint}</p>
      )}
      {existing ? (
        <p role="status">
          {request.data?.created && request.data.task_id === existing.task_id
            ? c.sent
            : c.alreadySent}{" "}
          <DateValue value={existing.requested_at} zone="Europe/Moscow" />.{" "}
          <DrillLink
            href={`/tasks?task=${encodeURIComponent(existing.task_id)}`}
            title={c.task}
          />
        </p>
      ) : (
        me.permissions.includes("integrations.request") && (
          <Button
            size="compact"
            disabled={!owner?.employee || request.isPending}
            onClick={() => request.mutate()}
          >
            {c.request}
          </Button>
        )
      )}
      <Failure error={request.error} />
    </div>
  );
}
