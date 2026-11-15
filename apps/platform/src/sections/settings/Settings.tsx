import { useState, type ReactNode } from "react";
import {
  useInfiniteQuery,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { toast } from "sonner";
import { api } from "../../api/client";
import type { Me } from "../../shell/model";
import { result } from "../../shell/model";
import { p12 as t } from "../../i18n/p12";
import {
  Badge,
  Button,
  Card,
  Checkbox,
  EmptyState,
  Input,
  Kpi,
  Select,
  Switch,
  Toolbar,
} from "../../ui/primitives";
import { Dialog, Tabs } from "../../ui/overlays";
import {
  DateValue,
  Failure,
  Missing,
  State,
  Status,
  Table,
  Value,
  record,
  rows,
  text,
} from "../../ui/Operations";
import {
  availableTabs,
  clock,
  invitationUrl,
  minute,
  notificationPrefs,
  quietValid,
  type Invitation,
  type NotificationPrefs,
  type SettingsTab,
  type User,
} from "./model";
import "../supply/supply.css";
const key = ["platform", "settings"] as const;
export default function Settings({
  me,
  profile,
}: {
  me: Me;
  profile: ReactNode;
}) {
  const [tab, setTab] = useState<SettingsTab>("profile");
  return (
    <div className="p12-settings stack dashboard-gap">
      <div className="p12-tabs">
        <Tabs
          label={t.settings}
          value={tab}
          onChange={(v) => setTab(v as SettingsTab)}
          items={availableTabs(me).map((value) => ({
            value,
            label: t.settingsTabs[value],
            content:
              tab === value ? (
                <div className="stack dashboard-gap" data-p12-settings={value}>
                  {value === "profile" ? (
                    <Card title={t.settingsTabs.profile}>{profile}</Card>
                  ) : value === "users" ? (
                    <Users me={me} />
                  ) : value === "integrations" ? (
                    <Integrations />
                  ) : value === "notifications" ? (
                    <Notifications />
                  ) : value === "audit" ? (
                    <Audit />
                  ) : value === "sessions" ? (
                    <Sessions />
                  ) : value === "ai" ? (
                    <AI />
                  ) : (
                    <Automation />
                  )}
                </div>
              ) : undefined,
          }))}
        />
      </div>
    </div>
  );
}
function Users({ me }: { me: Me }) {
  const client = useQueryClient();
  const query = useQuery({
    queryKey: [...key, "users"],
    queryFn: ({ signal }) => result(api.GET("/v3/admin/users", { signal })),
    staleTime: 60_000,
  });
  const [create, setCreate] = useState(false),
    [name, setName] = useState(""),
    [login, setLogin] = useState(""),
    [roles, setRoles] = useState<string[]>(["designer"]),
    [action, setAction] = useState<{
      user: User;
      kind: "roles" | "reset" | "active";
    } | null>(null),
    [invitation, setInvitation] = useState<Invitation | null>(null);
  const save = useMutation({
    gcTime: 0,
    mutationFn: async () => {
      if (action) {
        if (action.kind === "reset") {
          const inv = await result(
            api.POST("/v3/admin/users/{identity}/reset-password", {
              params: { path: { identity: action.user.id } },
              body: { version: action.user.version },
            }),
          );
          setInvitation(inv);
        } else
          await result(
            api.PUT("/v3/admin/users/{identity}", {
              params: { path: { identity: action.user.id } },
              body: {
                version: action.user.version,
                roles: (action.kind === "roles"
                  ? roles
                  : action.user.roles) as (keyof typeof t.roles)[],
                active:
                  action.kind === "active"
                    ? !action.user.active
                    : action.user.active,
              },
            }),
          );
      } else {
        const inv = await result(
          api.POST("/v3/admin/users", {
            body: { name, login, roles: roles as (keyof typeof t.roles)[] },
          }),
        );
        setInvitation(inv);
      }
      return null;
    },
    onSuccess: async () => {
      setCreate(false);
      setAction(null);
      setLogin("");
      setName("");
      await client.invalidateQueries({ queryKey: [...key, "users"] });
      toast.success(t.saved);
    },
  });
  return (
    <Card
      title={t.settingsTabs.users}
      aside={
        <div className="p12-actions">
          <Button onClick={() => void query.refetch()}>{t.refresh}</Button>
          <Button
            variant="primary"
            onClick={() => {
              save.reset();
              setRoles(["designer"]);
              setCreate(true);
            }}
          >
            {t.invite}
          </Button>
        </div>
      }
    >
      <State query={query} />
      {query.data &&
        (query.data.items.length ? (
          <Table
            label={t.settingsTabs.users}
            headings={[t.person, t.login, t.role, t.status, t.what]}
          >
            {query.data.items.map((user) => (
              <tr key={user.id}>
                <th scope="row">{user.name}</th>
                <td>{user.login}</td>
                <td>
                  {user.roles
                    .map((r) => text(me.available_roles[r], r))
                    .join(", ")}
                </td>
                <td>
                  <Badge tone={user.active ? "success" : "neutral"}>
                    {user.active
                      ? user.password_set
                        ? t.active
                        : t.invited
                      : t.inactive}
                  </Badge>
                </td>
                <td>
                  <div className="p12-actions">
                    {(["roles", "reset", "active"] as const).map((kind) => (
                      <Button
                        key={kind}
                        size="compact"
                        disabled={
                          save.isPending ||
                          (kind !== "roles" && user.subject === me.id) ||
                          (kind === "reset" && !user.active)
                        }
                        onClick={() => {
                          save.reset();
                          setRoles(user.roles);
                          setAction({ user, kind });
                        }}
                      >
                        {kind === "roles"
                          ? t.changeRoles
                          : kind === "reset"
                            ? t.reset
                            : user.active
                              ? t.disable
                              : t.enable}
                      </Button>
                    ))}
                  </div>
                </td>
              </tr>
            ))}
          </Table>
        ) : (
          <EmptyState title={t.noUsers} reason={t.invite} />
        ))}
      <Dialog
        open={create || !!action}
        onOpenChange={(v) => {
          if (!v && !save.isPending) {
            setCreate(false);
            setAction(null);
            save.reset();
          }
        }}
        title={
          action
            ? action.kind === "roles"
              ? t.changeRoles
              : action.kind === "reset"
                ? t.reset
                : action.user.active
                  ? t.disable
                  : t.enable
            : t.invite
        }
        description={t.userActionHint}
      >
        <form
          className="stack p12-form"
          onSubmit={(e) => {
            e.preventDefault();
            save.mutate();
          }}
        >
          {action ? (
            <strong>
              {action.user.name} · {action.user.login}
            </strong>
          ) : (
            <>
              <Input
                label={t.person}
                value={name}
                onChange={(e) => setName(e.target.value)}
                required
                maxLength={200}
              />
              <Input
                label={t.login}
                value={login}
                onChange={(e) => setLogin(e.target.value)}
                required
                minLength={3}
                maxLength={80}
                pattern="[a-zA-Z0-9][a-zA-Z0-9._-]{2,79}"
                autoComplete="off"
              />
            </>
          )}
          {(!action || action.kind === "roles") && (
            <fieldset className="p12-roles">
              <legend>{t.role}</legend>
              {Object.entries(t.roles).map(([value, label]) => (
                <label key={value}>
                  <Checkbox
                    label={label}
                    checked={roles.includes(value)}
                    onChange={(checked) =>
                      setRoles((old) =>
                        checked
                          ? [...old, value]
                          : old.filter((r) => r !== value),
                      )
                    }
                  />
                  {label}
                </label>
              ))}
            </fieldset>
          )}
          <Failure error={save.error} />
          <Button
            variant={
              action?.kind === "active" && action.user.active
                ? "danger"
                : "primary"
            }
            disabled={save.isPending || !roles.length}
            type="submit"
          >
            {action && action.kind !== "roles" ? t.confirm : t.save}
          </Button>
        </form>
      </Dialog>
      <Dialog
        open={!!invitation}
        onOpenChange={(v) => {
          if (!v) setInvitation(null);
        }}
        title={t.invitation}
        description={t.invitationHint}
      >
        {invitation && (
          <div className="stack p12-form">
            <div
              className="p12-invite"
              role="textbox"
              aria-readonly="true"
              aria-label={t.link}
              tabIndex={0}
            >
              {invitationUrl(invitation.setup_path, location.origin)}
            </div>
            <p>
              {t.expiresAt}: <DateValue value={invitation.expires_at} />
            </p>
            <Button
              onClick={() =>
                void navigator.clipboard
                  .writeText(
                    invitationUrl(invitation.setup_path, location.origin),
                  )
                  .then(() => toast.success(t.copied))
                  .catch(() => toast.error(t.copyFailed))
              }
            >
              {t.copy}
            </Button>
            <Button onClick={() => setInvitation(null)}>{t.done}</Button>
          </div>
        )}
      </Dialog>
    </Card>
  );
}
function Integrations() {
  const query = useQuery({
    queryKey: [...key, "integrations"],
    queryFn: ({ signal }) =>
      result(api.GET("/v3/settings/integrations", { signal })),
    staleTime: 60_000,
  });
  const data = query.data;
  return (
    <>
      <State query={query} />
      {data && (
        <>
          <Card
            title={t.settingsTabs.integrations}
            aside={
              <Button onClick={() => void query.refetch()}>{t.refresh}</Button>
            }
          >
            <Table
              label={t.token}
              headings={[t.provider, t.token, t.writeAccess]}
            >
              {Object.entries(data.tokens).map(([provider, value]) => (
                <tr key={provider}>
                  <th scope="row">
                    {t[provider as "wb" | "ozon" | "ym"] ?? provider}
                  </th>
                  <td>{value}</td>
                  <td>{data.write_access?.[provider] ?? t.missing}</td>
                </tr>
              ))}
            </Table>
            <p className="muted">{data.limits_reason}</p>
            {data.streams.length ? (
              <Table
                label={t.stream}
                headings={[
                  t.provider,
                  t.stream,
                  t.status,
                  t.lastSync,
                  t.interval,
                  t.nextAttempt,
                  t.reason,
                ]}
              >
                {data.streams.map((r, i) => (
                  <tr key={i}>
                    <th scope="row">
                      {t[r.provider as "wb" | "ozon" | "ym"] ?? r.provider}
                    </th>
                    <td>{r.name}</td>
                    <td>
                      <Status value={r.state} />
                    </td>
                    <td>
                      <DateValue value={r.last_success_at} time />
                    </td>
                    <td>
                      <Value value={r.interval_minutes} />
                    </td>
                    <td>
                      <DateValue value={r.next_attempt_at} />
                    </td>
                    <td>{r.error ?? t.unknown}</td>
                  </tr>
                ))}
              </Table>
            ) : (
              <EmptyState title={t.noStreams} reason={t.notLoaded} />
            )}
          </Card>
          <Card title={t.source}>
            <Table
              label={t.source}
              headings={[t.name, t.status, t.lastSync, t.snapshot]}
            >
              {(data.sources ?? []).map((r, i) => (
                <tr key={i}>
                  <th scope="row">{text(r.name)}</th>
                  <td>
                    <Status value={r.state} />
                  </td>
                  <td>
                    <DateValue value={r.last_success_at} time />
                  </td>
                  <td>
                    <DateValue value={r.as_of} />
                  </td>
                </tr>
              ))}
            </Table>
          </Card>
        </>
      )}
    </>
  );
}
function Notifications() {
  const query = useQuery({
    queryKey: [...key, "notifications"],
    queryFn: ({ signal }) =>
      result(api.GET("/v3/settings/notifications", { signal })),
    staleTime: 60_000,
  });
  const data = query.data,
    telegram = record(data?.telegram);
  return (
    <>
      <State query={query} />
      {data && (
        <>
          <NotificationForm
            key={text(data.preferences.version)}
            initial={notificationPrefs(data.preferences)}
            refresh={() => void query.refetch()}
          />
          <Card title={t.telegram}>
            <dl className="live-facts">
              {[
                [t.bot, telegram.token_configured],
                [t.bound, telegram.tenant_bound],
                [t.ready, telegram.ready],
              ].map(([label, value]) => (
                <div key={text(label)}>
                  <dt>{text(label)}</dt>
                  <dd>{value ? t.connected : t.notConnected}</dd>
                </div>
              ))}
            </dl>
            <h3>{t.report}</h3>
            {telegram.report ? (
              <dl className="live-facts">
                <div>
                  <dt>{t.status}</dt>
                  <dd>
                    {record(record(telegram.report).settings).enabled
                      ? t.enabled
                      : t.disabled}
                  </dd>
                </div>
              </dl>
            ) : (
              <p className="muted">{t.noReport}</p>
            )}
          </Card>
        </>
      )}
    </>
  );
}
function NotificationForm({
  initial,
  refresh,
}: {
  initial: NotificationPrefs;
  refresh: () => void;
}) {
  const [prefs, setPrefs] = useState(initial),
    [start, setStart] = useState(clock(initial.quiet_start)),
    [end, setEnd] = useState(clock(initial.quiet_end));
  const save = useMutation({
    mutationFn: () =>
      result(
        api.PUT("/v3/settings/notifications", {
          body: {
            ...prefs,
            quiet_start: minute(start),
            quiet_end: minute(end),
          },
        }),
      ),
    onSuccess: (data) => {
      setPrefs(notificationPrefs(data));
      refresh();
      toast.success(t.saved);
    },
  });
  const valid = quietValid(start, end);
  return (
    <Card title={t.settingsTabs.notifications}>
      <form
        className="stack p12-form"
        onSubmit={(e) => {
          e.preventDefault();
          if (valid) save.mutate();
        }}
      >
        <Switch
          label={t.notificationEnabled}
          checked={prefs.enabled ?? true}
          onChange={(enabled) => setPrefs({ ...prefs, enabled })}
        />
        <fieldset className="p12-roles">
          <legend>{t.notificationKinds}</legend>
          {Object.entries(t.kinds).map(([value, label]) => (
            <label key={value}>
              <Checkbox
                label={label}
                checked={
                  prefs.kinds?.includes(value as keyof typeof t.kinds) ?? false
                }
                onChange={(checked) =>
                  setPrefs({
                    ...prefs,
                    kinds: checked
                      ? [...(prefs.kinds ?? []), value as keyof typeof t.kinds]
                      : (prefs.kinds ?? []).filter((k) => k !== value),
                  })
                }
              />
              {label}
            </label>
          ))}
        </fieldset>
        <Select
          label={t.timezone}
          value={prefs.timezone ?? "Europe/Moscow"}
          options={[
            { value: "Europe/Moscow", label: "Europe/Moscow" },
            { value: "UTC", label: "UTC" },
          ]}
          onChange={(timezone) =>
            setPrefs({
              ...prefs,
              timezone: timezone as NotificationPrefs["timezone"],
            })
          }
        />
        <div className="row p12-wrap">
          <Input
            label={t.quietStart}
            type="time"
            value={start}
            onChange={(e) => setStart(e.target.value)}
          />
          <Input
            label={t.quietEnd}
            type="time"
            value={end}
            onChange={(e) => setEnd(e.target.value)}
          />
        </div>
        <p className="muted">{t.quietHint}</p>
        {!valid && <p role="alert">{t.invalidQuiet}</p>}
        <Failure error={save.error} />
        <Button
          type="submit"
          variant="primary"
          disabled={!valid || save.isPending}
        >
          {t.save}
        </Button>
      </form>
    </Card>
  );
}
function Audit() {
  const [area, setArea] = useState(""),
    [q, setQ] = useState(""),
    [days, setDays] = useState("30"),
    [people, setPeople] = useState(true);
  const query = useInfiniteQuery({
    queryKey: [...key, "audit", area, q, days, people],
    initialPageParam: "",
    queryFn: ({ pageParam, signal }) =>
      result(
        api.GET("/v3/settings/audit", {
          params: {
            query: {
              area: area || undefined,
              q: q || undefined,
              days: Number(days),
              people,
              before: pageParam || undefined,
            },
          },
          signal,
        }),
      ),
    getNextPageParam: (last) =>
      last.more ? (last.next ?? undefined) : undefined,
    staleTime: 60_000,
  });
  const items = query.data?.pages.flatMap((p) => p.items) ?? [];
  return (
    <Card title={t.settingsTabs.audit}>
      <Toolbar>
        <Input
          label={t.auditSearch}
          value={q}
          maxLength={120}
          onChange={(e) => setQ(e.target.value)}
        />
        <Select
          label={t.area}
          value={area}
          options={[
            { value: "", label: t.allAreas },
            ...Object.entries(query.data?.pages[0].areas ?? {}).map(
              ([value, label]) => ({ value, label }),
            ),
          ]}
          onChange={setArea}
        />
        <Select
          label={t.period}
          value={days}
          options={[7, 30, 90, 365].map((n) => ({
            value: String(n),
            label: String(n),
          }))}
          onChange={setDays}
        />
        <Switch label={t.people} checked={people} onChange={setPeople} />
      </Toolbar>
      <State query={query} />
      {query.data &&
        (items.length ? (
          <Table
            label={t.settingsTabs.audit}
            headings={[t.when, t.who, t.what, t.area]}
          >
            {items.map((r, i) => (
              <tr key={`${text(r.id)}:${i}`}>
                <td>
                  <DateValue value={r.at} time />
                </td>
                <td>{text(r.who)}</td>
                <td>
                  {text(r.text)}
                  <small>
                    {Array.isArray(r.facts)
                      ? r.facts.map((f) => text(f)).join(" · ")
                      : ""}
                  </small>
                </td>
                <td>{text(r.area_name)}</td>
              </tr>
            ))}
          </Table>
        ) : (
          <EmptyState title={t.auditEmpty} reason={t.noMatches} />
        ))}
      {query.hasNextPage && (
        <Button
          disabled={query.isFetchingNextPage}
          onClick={() => void query.fetchNextPage()}
        >
          {t.more}
        </Button>
      )}
    </Card>
  );
}
function Sessions() {
  const query = useQuery({
    queryKey: [...key, "sessions"],
    queryFn: ({ signal }) =>
      result(api.GET("/v3/settings/sessions", { signal })),
    staleTime: 30_000,
  });
  const [confirm, setConfirm] = useState(false);
  const save = useMutation({
    mutationFn: () => result(api.POST("/v3/settings/sessions/revoke-others")),
    onSuccess: () => {
      setConfirm(false);
      void query.refetch();
      toast.success(t.ended);
    },
  });
  return (
    <Card
      title={t.ownSessions}
      aside={
        <Button
          disabled={!query.data?.sessions.some((r) => !r.is_current)}
          onClick={() => {
            save.reset();
            setConfirm(true);
          }}
        >
          {t.endOthers}
        </Button>
      }
    >
      <p className="muted">{t.sessionsHint}</p>
      <State query={query} />
      {query.data && (
        <Table label={t.ownSessions} headings={[t.status, t.expiresSession]}>
          {query.data.sessions.map((r) => (
            <tr key={text(r.id)}>
              <th scope="row">{r.is_current ? t.current : t.another}</th>
              <td>
                <DateValue value={r.expires_at} time />
              </td>
            </tr>
          ))}
        </Table>
      )}
      <Dialog
        open={confirm}
        onOpenChange={(v) => {
          if (!save.isPending) setConfirm(v);
        }}
        title={t.endOthers}
        description={t.endHint}
      >
        <Failure error={save.error} />
        <Button
          variant="danger"
          disabled={save.isPending}
          onClick={() => save.mutate()}
        >
          {t.confirm}
        </Button>
      </Dialog>
    </Card>
  );
}
function AI() {
  const query = useQuery({
    queryKey: [...key, "ai"],
    queryFn: ({ signal }) => result(api.GET("/v3/settings/ai", { signal })),
    staleTime: 10_000,
  });
  const data = query.data;
  return (
    <>
      <State query={query} />
      {data && (
        <>
          <div className="kpi-grid">
            <Kpi
              hint={t.readOnly}
              label={t.slots}
              value={<Value value={data.slots} />}
            />
            <Kpi
              hint={t.readOnly}
              label={t.dailyLimit}
              value={<Value value={data.daily_limit} />}
            />
          </div>
          <Card
            title={t.queue}
            aside={
              <Button onClick={() => void query.refetch()}>{t.refresh}</Button>
            }
          >
            {data.queue.length ? (
              <Table
                label={t.queue}
                headings={[
                  t.taskCode,
                  t.status,
                  t.created,
                  t.finished,
                  t.attempts,
                ]}
              >
                {data.queue.map((r) => (
                  <tr key={text(r.id)}>
                    <th scope="row">{text(r.task_code)}</th>
                    <td>
                      <Status value={r.status} />
                    </td>
                    <td>
                      <DateValue value={r.created_at} time />
                    </td>
                    <td>
                      <DateValue value={r.finished_at} />
                    </td>
                    <td>
                      <Value value={r.attempts} />
                    </td>
                  </tr>
                ))}
              </Table>
            ) : (
              <EmptyState title={t.empty} reason={t.queue} />
            )}
          </Card>
          <Card title={t.routes}>
            <Table
              label={t.routes}
              headings={[t.taskCode, t.provider, t.status]}
            >
              {rows(data.gateway.routes).map((r, i) => (
                <tr key={i}>
                  <th scope="row">{text(r.task_code)}</th>
                  <td>{text(r.provider)}</td>
                  <td>{r.enabled ? t.enabled : t.disabled}</td>
                </tr>
              ))}
            </Table>
          </Card>
          <Card title={t.budgets}>
            <p className="muted">{t.budgetHint}</p>
            {rows(data.gateway.budgets).length ? (
              <Table
                label={t.budgets}
                headings={[t.source, t.budgetLimit, t.spent, t.reserved]}
              >
                {rows(data.gateway.budgets).map((r, i) => (
                  <tr key={i}>
                    <th scope="row">
                      {t.scopes[text(r.scope) as keyof typeof t.scopes] ??
                        text(r.scope)}
                    </th>
                    <td>
                      <Value value={r.monthly_limit} />
                    </td>
                    <td>
                      <Value value={r.spent} />
                    </td>
                    <td>
                      <Value value={r.reserved} />
                    </td>
                  </tr>
                ))}
              </Table>
            ) : (
              <Missing reason={t.budgets} />
            )}
          </Card>
        </>
      )}
    </>
  );
}
function Automation() {
  const query = useQuery({
    queryKey: [...key, "automation"],
    queryFn: ({ signal }) =>
      result(api.GET("/v3/settings/automation", { signal })),
    staleTime: 30_000,
  });
  return (
    <Card title={t.settingsTabs.automation} aside={<Badge>{t.readOnly}</Badge>}>
      <p className="muted">{t.automationHint}</p>
      <State query={query} />
      {query.data && (
        <>
          <dl className="live-facts">
            {Object.entries(query.data.flags).map(([flag, value]) => (
              <div key={flag}>
                <dt>{t.flags[flag as keyof typeof t.flags] ?? flag}</dt>
                <dd>{value ? t.enabled : t.disabled}</dd>
              </div>
            ))}
          </dl>
          <h3>{t.liveKinds}</h3>
          <p>{query.data.live_kinds.join(", ") || t.noLiveKinds}</p>
          <Table label={t.rules} headings={[t.name, t.status, t.lastRun]}>
            {(query.data.rules ?? []).map((r, i) => (
              <tr key={i}>
                <th scope="row">{text(r.name)}</th>
                <td>
                  <Status value={r.mode} />
                </td>
                <td>
                  <DateValue value={r.last_run_at} time />
                </td>
              </tr>
            ))}
          </Table>
        </>
      )}
    </Card>
  );
}
