import { FormSection } from "../../ui/primitives";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../api/client";
import { result, type Me } from "../../shell/model";
import { Button, Card, Input, Select, Switch } from "../../ui/primitives";
import { Dialog } from "../../ui/overlays";
import PeriodPicker from "../../ui/PeriodPicker";
import {
  DateValue,
  Failure,
  State,
  Status,
  Table,
  record,
  text,
  type Row,
} from "../../ui/Operations";
import { t } from "./p18-copy";
import { adminKey } from "./p18-model";

type Mode = "edit" | "checkpoint" | "reprocess";
export default function LocalStreams({ me }: { me: Me }) {
  const client = useQueryClient();
  const list = useQuery({
    queryKey: [...adminKey, "local-streams"],
    queryFn: () => result(api.GET("/v3/settings/local-streams")),
  });
  const templates = useQuery({
    queryKey: [...adminKey, "templates"],
    queryFn: () => result(api.GET("/v3/settings/local-streams/templates")),
  });
  const requests = useQuery({
    queryKey: [...adminKey, "reprocess"],
    queryFn: () => result(api.GET("/v3/settings/reprocess-requests")),
  });
  const [edit, setEdit] = useState<{ row?: Row; mode: Mode }>();
  const [verify, setVerify] = useState<Row>();
  const canWrite = me.permissions.includes("integrations.write");
  const refresh = async () => {
    await client.invalidateQueries({ queryKey: adminKey });
  };
  const action = useMutation({
    mutationFn: (row: Row) =>
      result(
        api.PATCH("/v3/settings/reprocess-requests/{identity}", {
          params: { path: { identity: text(row.id) } },
          body: { version: Number(row.version), action: "cancel" },
        }),
      ),
    onSuccess: refresh,
  });
  return (
    <Card
      className="p18-card"
      title={t.localStreams}
      aside={
        canWrite && (
          <Button type="button" onClick={() => setEdit({ mode: "edit" })}>
            {t.registerStream}
          </Button>
        )
      }
    >
      <p className="muted">{t.localHint}</p>
      <State query={list} />
      <State query={templates} />
      {list.data && (
        <Table
          label={t.localStreams}
          headings={[t.name, t.template, t.interval, t.status, t.actions]}
        >
          {list.data.map((row) => (
            <tr key={text(row.id)}>
              <th scope="row">{text(row.name)}</th>
              <td>
                {text(
                  templates.data?.find((v) => v.key === row.template_key)
                    ?.title,
                  text(row.template_key),
                )}
              </td>
              <td>{text(row.interval_minutes)}</td>
              <td>{row.active ? t.enabled : t.disabled}</td>
              <td>
                {canWrite && (
                  <div className="p18-actions">
                    {(["edit", "checkpoint", "reprocess"] as const).map(
                      (mode) => (
                        <Button
                          type="button"
                          key={mode}
                          onClick={() => setEdit({ row, mode })}
                        >
                          {mode === "edit"
                            ? t.configure
                            : mode === "checkpoint"
                              ? t.checkpoint
                              : t.reprocess}
                        </Button>
                      ),
                    )}
                  </div>
                )}
              </td>
            </tr>
          ))}
        </Table>
      )}
      <h3>{t.requests}</h3>
      <State query={requests} />
      <Failure error={action.error} />
      {!!requests.data?.length && (
        <Table
          label={t.requests}
          headings={[t.name, t.reason, t.status, t.actions]}
        >
          {requests.data.map((row) => (
            <tr key={text(row.id)}>
              <th scope="row">
                {text(list.data?.find((v) => v.id === row.stream_id)?.name)}
              </th>
              <td>{text(row.reason)}</td>
              <td>
                <Status value={row.status} />
              </td>
              <td>
                {canWrite && row.status === "pending" && (
                  <div className="p18-actions">
                    <Button
                      type="button"
                      disabled={action.isPending}
                      onClick={() => action.mutate(row)}
                    >
                      {t.cancelRequest}
                    </Button>
                    <Button type="button" onClick={() => setVerify(row)}>
                      {t.verify}
                    </Button>
                  </div>
                )}
              </td>
            </tr>
          ))}
        </Table>
      )}
      <Dialog
        description={t.localHint}
        open={!!edit}
        onOpenChange={(open) => {
          if (!open) setEdit(undefined);
        }}
        title={
          edit?.mode === "checkpoint"
            ? t.checkpoint
            : edit?.mode === "reprocess"
              ? t.reprocess
              : t.configure
        }
      >
        {edit && (
          <LocalForm
            key={`${text(edit.row?.id)}-${edit.mode}`}
            row={edit.row}
            mode={edit.mode}
            templates={templates.data ?? []}
            done={() => {
              setEdit(undefined);
              void refresh();
            }}
          />
        )}
      </Dialog>
      <Dialog
        description={t.localHint}
        open={!!verify}
        onOpenChange={(open) => {
          if (!open) setVerify(undefined);
        }}
        title={t.verify}
      >
        {verify && (
          <Verify
            request={verify}
            done={() => {
              setVerify(undefined);
              void refresh();
            }}
          />
        )}
      </Dialog>
    </Card>
  );
}

function LocalForm({
  row,
  mode,
  templates,
  done,
}: {
  row?: Row;
  mode: Mode;
  templates: Row[];
  done: () => void;
}) {
  const accounts = useQuery({
    queryKey: [...adminKey, "local-stream-accounts"],
    queryFn: () => result(api.GET("/v3/settings/local-stream-accounts")),
  });
  const [template, setTemplate] = useState(
    text(row?.template_key, text(templates[0]?.key, "local.catalog")),
  );
  const [name, setName] = useState(text(row?.name, "")),
    [account, setAccount] = useState(text(row?.account_scope, "local")),
    [stream, setStream] = useState(text(row?.import_stream, ""));
  const [active, setActive] = useState(row?.active !== false),
    [interval, setInterval] = useState(text(row?.interval_minutes, "1440"));
  const [cursorKind, setCursorKind] = useState<
      "page" | "offset" | "date" | "batch"
    >("page"),
    [cursor, setCursor] = useState("0"),
    [reason, setReason] = useState("");
  const [asOf, setAsOf] = useState(new Date().toISOString().slice(0, 10)),
    [reset, setReset] = useState(false);
  const [batch, setBatch] = useState(""),
    [start, setStart] = useState(asOf),
    [end, setEnd] = useState(asOf);
  const batches = useQuery({
    queryKey: [...adminKey, "batches", row?.id],
    queryFn: () =>
      result(
        api.GET("/v3/settings/local-streams/{identity}/batches", {
          params: { path: { identity: text(row?.id) } },
        }),
      ),
    enabled: !!row && mode === "reprocess",
  });
  const checkpoints = useQuery({
    queryKey: [...adminKey, "checkpoints", row?.id],
    queryFn: () =>
      result(
        api.GET("/v3/settings/local-streams/{identity}/checkpoints", {
          params: { path: { identity: text(row?.id) } },
        }),
      ),
    enabled: !!row && mode === "checkpoint",
  });
  const [requestKey] = useState(() => crypto.randomUUID());
  const mutation = useMutation({
    mutationFn: () => {
      const params = { path: { identity: text(row?.id) } };
      if (mode === "checkpoint")
        return result(
          api.PUT("/v3/settings/local-streams/{identity}/checkpoint", {
            params,
            body: {
              version: Number(row?.checkpoint_version),
              cursor_kind: cursorKind,
              cursor_value: cursor,
              declared_as_of: `${asOf}T00:00:00Z`,
              source_ref: reason,
              reset,
            },
          }),
        );
      if (mode === "reprocess")
        return result(
          api.POST("/v3/settings/local-streams/{identity}/reprocess", {
            params,
            body: {
              version: Number(row?.version),
              batch_id: batch,
              reason,
              idempotency_key: requestKey,
              ...(row?.financial ? { start, end } : {}),
            },
          }),
        );
      const body = {
        template_key: template,
        account_scope: account,
        name,
        import_stream: stream || null,
        active,
        interval_minutes: Number(interval),
      };
      return row
        ? result(
            api.PUT("/v3/settings/local-streams/{identity}", {
              params,
              body: { ...body, version: Number(row.version) },
            }),
          )
        : result(api.POST("/v3/settings/local-streams", { body }));
    },
    onSuccess: done,
  });
  return (
    <form
      className="p18-form"
      onSubmit={(e) => {
        e.preventDefault();
        mutation.mutate();
      }}
    >
      <FormSection>
        {mode === "edit" ? (
          <>
            <fieldset disabled={!!row}>
              <Select
                label={t.template}
                value={template}
                options={templates.map((v) => ({
                  value: text(v.key),
                  label: text(v.title),
                }))}
                onChange={(value) => {
                  setTemplate(value);
                  const system = templates.find(
                    (item) => item.key === value,
                  )?.system;
                  setAccount(
                    system === "local"
                      ? "local"
                      : text(
                          accounts.data?.find((item) => item.system === system)
                            ?.id,
                          "",
                        ),
                  );
                }}
              />
            </fieldset>
            {templates.find((item) => item.key === template)?.system !==
              "local" && (
              <>
                <State query={accounts} />
                <fieldset disabled={!!row}>
                  <Select
                    label={t.account}
                    value={account}
                    onChange={setAccount}
                    options={(accounts.data ?? [])
                      .filter(
                        (item) =>
                          item.system ===
                          templates.find((item) => item.key === template)
                            ?.system,
                      )
                      .map((item) => ({
                        value: text(item.id),
                        label: text(item.name),
                      }))}
                  />
                </fieldset>
              </>
            )}
            <Input
              label={t.name}
              value={name}
              onChange={(e) => setName(e.target.value)}
              minLength={3}
              maxLength={200}
              required
            />
            <Input
              label={t.importStream}
              value={stream}
              onChange={(e) => setStream(e.target.value)}
              maxLength={200}
            />
            <Switch label={t.enabled} checked={active} onChange={setActive} />
            <Input
              label={t.interval}
              type="number"
              min={5}
              max={10080}
              value={interval}
              onChange={(e) => setInterval(e.target.value)}
              required
            />
          </>
        ) : mode === "checkpoint" ? (
          <>
            <Select
              label={t.cursorKind}
              value={cursorKind}
              onChange={(v) => setCursorKind(v as typeof cursorKind)}
              options={[
                { value: "page", label: t.cursorKinds.page },
                { value: "offset", label: t.cursorKinds.offset },
                { value: "date", label: t.cursorKinds.date },
                { value: "batch", label: t.batch },
              ]}
            />
            {cursorKind === "date" ? (
              <PeriodPicker
                mode="date"
                label={t.cursor}
                value={cursor}
                onChange={setCursor}
                required
              />
            ) : (
              <Input
                label={t.cursor}
                value={cursor}
                onChange={(e) => setCursor(e.target.value)}
                required
                maxLength={100}
              />
            )}
            <PeriodPicker
              mode="date"
              label={t.asOf}
              value={asOf}
              onChange={setAsOf}
              required
            />
            <Input
              label={t.source}
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              required
              minLength={3}
              maxLength={1000}
            />
            <Switch label={t.reset} checked={reset} onChange={setReset} />
            <State query={checkpoints} />
            {checkpoints.data?.map((v) => (
              <p key={text(v.version)}>
                {t.version} {text(v.version)} ·{" "}
                {text(record(v.position).cursor_value)} ·{" "}
                <DateValue value={v.created_at} time />
              </p>
            ))}
          </>
        ) : (
          <>
            <State query={batches} />
            <Select
              label={t.batch}
              value={batch}
              onChange={setBatch}
              options={(batches.data ?? []).map((v) => ({
                value: text(v.id),
                label: `${text(v.source_key)} · ${text(v.revision)}`,
              }))}
            />
            {!!row?.financial && (
              <>
                <PeriodPicker
                  mode="date"
                  label={t.since}
                  value={start}
                  onChange={setStart}
                  required
                />
                <PeriodPicker
                  mode="date"
                  label={t.until}
                  value={end}
                  onChange={setEnd}
                  min={start}
                  required
                />
              </>
            )}
            <Input
              label={t.reason}
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              required
              minLength={3}
              maxLength={2000}
            />
          </>
        )}
        <Failure error={mutation.error} />
        <Button
          type="submit"
          variant="primary"
          disabled={mutation.isPending || (mode === "reprocess" && !batch)}
        >
          {t.save}
        </Button>
      </FormSection>
    </form>
  );
}
function Verify({ request, done }: { request: Row; done: () => void }) {
  const [batch, setBatch] = useState("");
  const query = useQuery({
    queryKey: [...adminKey, "batches", request.stream_id],
    queryFn: () =>
      result(
        api.GET("/v3/settings/local-streams/{identity}/batches", {
          params: { path: { identity: text(request.stream_id) } },
        }),
      ),
  });
  const mutation = useMutation({
    mutationFn: () =>
      result(
        api.PATCH("/v3/settings/reprocess-requests/{identity}", {
          params: { path: { identity: text(request.id) } },
          body: {
            version: Number(request.version),
            action: "verify",
            evidence_batch_id: batch,
          },
        }),
      ),
    onSuccess: done,
  });
  return (
    <form
      className="p18-form"
      onSubmit={(e) => {
        e.preventDefault();
        mutation.mutate();
      }}
    >
      <FormSection>
        <State query={query} />
        <Select
          label={t.batch}
          value={batch}
          onChange={setBatch}
          options={(query.data ?? []).map((v) => ({
            value: text(v.id),
            label: `${text(v.source_key)} · ${text(v.revision)}`,
          }))}
        />
        <Failure error={mutation.error} />
        <Button type="submit" disabled={!batch || mutation.isPending}>
          {t.verify}
        </Button>
      </FormSection>
    </form>
  );
}
