import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api } from "../../api/client";
import type { components } from "../../api/schema";
import { externalAccess as t } from "../../i18n/terms";
import { result } from "../../shell/model";
import { DateValue, Failure, State } from "../../ui/Operations";
import { Dialog } from "../../ui/overlays";
import {
  Badge,
  Button,
  Card,
  Checkbox,
  Input,
  Select,
} from "../../ui/primitives";
import "./external-access.css";

const key = ["platform", "settings", "external"] as const;
const tokenKey = [...key, "tokens"];
const hookKey = [...key, "webhooks"];
type Token = components["schemas"]["TokenInfo"];
type Scope = Token["scopes"][number];
type Webhook = components["schemas"]["HookInfo"];
type Event = Webhook["events"][number];

const dataset: Record<Scope, string> = {
  sales: "sales",
  finance: "pnl",
  catalog: "stock",
  tasks: "tasks",
  reports: "report",
  tables: "table",
};

function Copy({ value, label }: { value: string; label: string }) {
  async function copy() {
    try {
      await navigator.clipboard.writeText(value);
      toast.success(t.copied);
    } catch {
      toast.error(t.copyFailed);
    }
  }
  return (
    <div className="ext-copy">
      <Input
        label={label}
        value={value}
        readOnly
        onFocus={(event) => event.currentTarget.select()}
      />
      <Button onClick={() => void copy()}>{t.copy}</Button>
    </div>
  );
}

function Choices<K extends string>({
  label,
  labels,
  values,
  onChange,
}: {
  label: string;
  labels: Partial<Record<K, string>>;
  values: K[];
  onChange: (value: K[]) => void;
}) {
  return (
    <fieldset className="ext-choices">
      <legend>{label}</legend>
      {(Object.keys(labels) as K[]).map((value) => (
        <label key={value}>
          <Checkbox
            label={labels[value] ?? value}
            checked={values.includes(value)}
            onChange={(checked) =>
              onChange(
                checked
                  ? [...values, value]
                  : values.filter((x) => x !== value),
              )
            }
          />
          <span>{labels[value]}</span>
        </label>
      ))}
    </fieldset>
  );
}

function TokenSecret({
  issued,
  close,
}: {
  issued: components["schemas"]["TokenIssued"];
  close: () => void;
}) {
  const [scope, setScope] = useState<Scope>(issued.scopes[0]);
  const [id, setId] = useState("");
  const needsId = scope === "reports" || scope === "tables";
  const url = new URL(
    `https://platform.slimteam.ru/api/v3/export/${dataset[scope]}.csv`,
  );
  if (needsId) url.searchParams.set("id", id.trim());
  url.searchParams.set("token", issued.token);
  return (
    <div className="stack ext-secret" aria-live="polite">
      <p>{t.tokenOnce}</p>
      <Copy value={issued.token} label={t.tokenValue} />
      <Select
        label={t.formulaDataset}
        value={scope}
        onChange={(next) => setScope(next as Scope)}
        options={issued.scopes.map((value) => ({
          value,
          label: t.scope[value],
        }))}
      />
      {needsId && (
        <Input
          label={t.documentId}
          value={id}
          onChange={(event) => setId(event.target.value)}
        />
      )}
      {!needsId || id.trim() ? (
        <Copy label={t.formula} value={`=IMPORTDATA("${url}")`} />
      ) : null}
      <p className="muted small">{t.formulaIntro}</p>
      <Button onClick={close}>{t.closeSecret}</Button>
    </div>
  );
}

function TokenPanel({ permissions }: { permissions: readonly string[] }) {
  const client = useQueryClient();
  const [name, setName] = useState("");
  const [days, setDays] = useState("90");
  const [scopes, setScopes] = useState<Scope[]>([]);
  const [issued, setIssued] = useState<
    components["schemas"]["TokenIssued"] | null
  >(null);
  const [confirm, setConfirm] = useState<Token | null>(null);
  const list = useQuery({
    queryKey: tokenKey,
    queryFn: ({ signal }) =>
      result(api.GET("/v3/settings/api-tokens", { signal })),
  });
  const issue = useMutation({
    gcTime: 0,
    mutationFn: () =>
      result(
        api.POST("/v3/settings/api-tokens", {
          body: { name, scopes, days: Number(days) },
        }),
      ),
    onSuccess: (value) => {
      setIssued(value);
      setName("");
      void client.invalidateQueries({ queryKey: tokenKey });
    },
  });
  const revoke = useMutation({
    mutationFn: (id: string) =>
      result(
        api.DELETE("/v3/settings/api-tokens/{identity}", {
          params: { path: { identity: id } },
        }),
      ),
    onSuccess: (value) => {
      setConfirm(null);
      if (issued?.id === value.id) setIssued(null);
      void client.invalidateQueries({ queryKey: tokenKey });
    },
  });
  const allowed = Object.fromEntries(
    (Object.keys(t.scope) as Scope[])
      .filter((scope) => permissions.includes(`${scope}.read`))
      .map((scope) => [scope, t.scope[scope]]),
  );

  return (
    <Card title={t.tokens}>
      <div className="stack">
        <p className="muted">{t.tokenIntro}</p>
        <form
          className="stack"
          onSubmit={(event) => {
            event.preventDefault();
            setIssued(null);
            issue.mutate();
          }}
        >
          <div className="ext-fields">
            <Input
              label={t.name}
              required
              maxLength={100}
              value={name}
              onChange={(event) => setName(event.target.value)}
            />
            <Input
              label={t.days}
              type="number"
              min={1}
              max={365}
              required
              value={days}
              onChange={(event) => setDays(event.target.value)}
            />
          </div>
          <Choices
            label={t.scopes}
            labels={allowed}
            values={scopes}
            onChange={setScopes}
          />
          <Failure error={issue.error} />
          <Button
            type="submit"
            variant="primary"
            disabled={!name.trim() || !scopes.length || issue.isPending}
          >
            {t.issue}
          </Button>
        </form>
        {issued && (
          <TokenSecret
            key={issued.id}
            issued={issued}
            close={() => {
              setIssued(null);
              issue.reset();
            }}
          />
        )}
        <State query={list} />
        {list.data?.length === 0 && <p className="muted">{t.tokenEmpty}</p>}
        {list.data?.length ? (
          <ul className="ext-list">
            {list.data.map((token) => {
              const expired = Date.parse(token.expires_at) <= Date.now();
              return (
                <li key={token.id} className="ext-item">
                  <div className="ext-item-main">
                    <strong>{token.name}</strong> <code>{token.prefix}…</code>
                    {token.revoked_at && <Badge>{t.revoked}</Badge>}
                    {!token.revoked_at && expired && <Badge>{t.expired}</Badge>}
                    <p>
                      {token.scopes.map((scope) => t.scope[scope]).join(", ")}
                    </p>
                    <dl className="ext-meta">
                      <dt>{t.expiry}</dt>
                      <dd>
                        <DateValue
                          value={token.expires_at}
                          zone="Europe/Moscow"
                        />
                      </dd>
                      <dt>{t.lastUse}</dt>
                      <dd>
                        {token.last_used_at ? (
                          <DateValue
                            value={token.last_used_at}
                            time
                            zone="Europe/Moscow"
                          />
                        ) : (
                          t.never
                        )}
                      </dd>
                    </dl>
                  </div>
                  {!token.revoked_at && !expired && (
                    <Button
                      onClick={() => {
                        revoke.reset();
                        setConfirm(token);
                      }}
                    >
                      {t.revoke}
                    </Button>
                  )}
                </li>
              );
            })}
          </ul>
        ) : null}
        {confirm && (
          <Dialog
            open
            title={t.revoke}
            description={t.confirmRevoke(confirm.name)}
            onOpenChange={(open) => {
              if (!open) setConfirm(null);
            }}
          >
            <div className="stack">
              <Failure error={revoke.error} />
              <div className="row">
                <Button onClick={() => setConfirm(null)}>{t.cancel}</Button>
                <Button
                  variant="danger"
                  disabled={revoke.isPending}
                  onClick={() => revoke.mutate(confirm.id)}
                >
                  {t.revoke}
                </Button>
              </div>
            </div>
          </Dialog>
        )}
      </div>
    </Card>
  );
}

function Deliveries({ hook }: { hook: Webhook }) {
  const client = useQueryClient();
  const queryKey = [...hookKey, hook.id, "deliveries"];
  const list = useQuery({
    queryKey,
    queryFn: ({ signal }) =>
      result(
        api.GET("/v3/settings/webhooks/{identity}/deliveries", {
          params: { path: { identity: hook.id } },
          signal,
        }),
      ),
    refetchInterval: 5_000,
  });
  const retry = useMutation({
    mutationFn: (delivery_id: string) =>
      result(
        api.POST(
          "/v3/settings/webhooks/{identity}/deliveries/{delivery_id}/retry",
          {
            params: { path: { identity: hook.id, delivery_id } },
          },
        ),
      ),
    onSuccess: () => void client.invalidateQueries({ queryKey }),
  });
  return (
    <div className="stack">
      <State query={list} />
      <Failure error={retry.error} />
      {list.data?.length === 0 && <p className="muted">{t.deliveryEmpty}</p>}
      {list.data?.length ? (
        <ul className="ext-list">
          {list.data.map((row) => (
            <li className="ext-item" key={row.id}>
              <div className="ext-item-main">
                <strong>
                  {t.webhookEvent[row.event as keyof typeof t.webhookEvent]}
                </strong>
                <div className="row ext-wrap">
                  <Badge>{t.deliveryStatus[row.status]}</Badge>
                  {row.code && <small>{t.httpStatus(row.code)}</small>}
                  <small>{t.attempts(row.attempts)}</small>
                  <DateValue
                    value={row.last_at ?? row.created_at}
                    time
                    zone="Europe/Moscow"
                  />
                </div>
                {row.history?.length ? (
                  <details>
                    <summary>{t.history}</summary>
                    <ul>
                      {row.history.map((attempt, index) => (
                        <li key={index}>
                          <DateValue
                            value={attempt.created_at}
                            time
                            zone="Europe/Moscow"
                          />
                          {" · "}
                          {
                            t.deliveryStatus[
                              attempt.status as keyof typeof t.deliveryStatus
                            ]
                          }{" "}
                          {attempt.code ? t.httpStatus(attempt.code) : null}
                        </li>
                      ))}
                    </ul>
                  </details>
                ) : null}
              </div>
              {hook.enabled &&
                (row.status === "retry" || row.status === "failed") && (
                  <Button
                    onClick={() => retry.mutate(row.id)}
                    disabled={retry.isPending}
                  >
                    {t.retry}
                  </Button>
                )}
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}

function Webhooks() {
  const client = useQueryClient();
  const [name, setName] = useState("");
  const [url, setUrl] = useState("");
  const [events, setEvents] = useState<Event[]>([]);
  const [issued, setIssued] = useState<
    components["schemas"]["HookIssued"] | null
  >(null);
  const [active, setActive] = useState<string | null>(null);
  const list = useQuery({
    queryKey: hookKey,
    queryFn: ({ signal }) =>
      result(api.GET("/v3/settings/webhooks", { signal })),
    refetchInterval: 15_000,
  });
  const create = useMutation({
    gcTime: 0,
    mutationFn: () =>
      result(
        api.POST("/v3/settings/webhooks", {
          body: { name, url, events, enabled: true },
        }),
      ),
    onSuccess: (value) => {
      setIssued(value);
      setName("");
      setUrl("");
      void client.invalidateQueries({ queryKey: hookKey });
    },
  });
  const enabled = useMutation({
    mutationFn: (hook: Webhook) =>
      result(
        api.PATCH("/v3/settings/webhooks/{identity}", {
          params: { path: { identity: hook.id } },
          body: { enabled: !hook.enabled },
        }),
      ),
    onSuccess: () => void client.invalidateQueries({ queryKey: hookKey }),
  });
  const test = useMutation({
    mutationFn: (identity: string) =>
      result(
        api.POST("/v3/settings/webhooks/{identity}/test", {
          params: { path: { identity } },
        }),
      ),
    onSuccess: (row) => {
      setActive(row.webhook_id);
      toast.success(t.webhookQueued);
      void client.invalidateQueries({ queryKey: hookKey });
    },
  });
  const eventLabels = Object.fromEntries(
    Object.entries(t.webhookEvent).filter(
      ([event]) => event !== "webhook.test",
    ),
  );
  return (
    <Card title={t.webhooks}>
      <div className="stack">
        <p className="muted">{t.webhookIntro}</p>
        <form
          className="stack"
          onSubmit={(event) => {
            event.preventDefault();
            setIssued(null);
            create.mutate();
          }}
        >
          <div className="ext-fields">
            <Input
              label={t.name}
              required
              maxLength={100}
              value={name}
              onChange={(event) => setName(event.target.value)}
            />
            <Input
              label={t.webhookUrl}
              type="url"
              required
              maxLength={2048}
              value={url}
              onChange={(event) => setUrl(event.target.value)}
            />
          </div>
          <Choices
            label={t.webhookEvents}
            labels={eventLabels}
            values={events}
            onChange={setEvents}
          />
          <Failure error={create.error} />
          <Button
            type="submit"
            variant="primary"
            disabled={
              !name.trim() || !url.trim() || !events.length || create.isPending
            }
          >
            {t.webhookAdd}
          </Button>
        </form>
        {issued && (
          <div className="stack ext-secret" aria-live="polite">
            <p>{t.webhookOnce}</p>
            <Copy label={t.webhookSecret} value={issued.secret} />
            <Button
              onClick={() => {
                setIssued(null);
                create.reset();
              }}
            >
              {t.closeSecret}
            </Button>
          </div>
        )}
        <State query={list} />
        <Failure error={enabled.error ?? test.error} />
        {list.data?.length === 0 && <p className="muted">{t.webhookEmpty}</p>}
        {list.data?.length ? (
          <ul className="ext-list">
            {list.data.map((hook) => (
              <li key={hook.id} className="ext-item ext-hook">
                <div className="ext-item-main">
                  <strong>{hook.name}</strong>
                  <Badge>
                    {hook.enabled ? t.webhookEnabled : t.webhookDisabled}
                  </Badge>
                  <p className="ext-address">{hook.url}</p>
                  <p>
                    {hook.events
                      .map((event) => t.webhookEvent[event])
                      .join(", ")}
                  </p>
                </div>
                <div className="row ext-wrap">
                  <Button
                    onClick={() =>
                      setActive(active === hook.id ? null : hook.id)
                    }
                    aria-expanded={active === hook.id}
                  >
                    {t.deliveries}
                  </Button>
                  {hook.enabled && (
                    <Button
                      disabled={test.isPending}
                      onClick={() => test.mutate(hook.id)}
                    >
                      {t.webhookTest}
                    </Button>
                  )}
                  <Button
                    disabled={enabled.isPending}
                    onClick={() => enabled.mutate(hook)}
                  >
                    {hook.enabled ? t.webhookOff : t.webhookOn}
                  </Button>
                </div>
                {active === hook.id && <Deliveries hook={hook} />}
              </li>
            ))}
          </ul>
        ) : null}
      </div>
    </Card>
  );
}

export default function ExternalAccess({
  permissions,
}: {
  permissions: readonly string[];
}) {
  return (
    <div className="stack">
      <TokenPanel permissions={permissions} />
      <Webhooks />
    </div>
  );
}
