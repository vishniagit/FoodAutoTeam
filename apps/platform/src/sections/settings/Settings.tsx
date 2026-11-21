import AttentionThresholds from "./AttentionThresholds";
import CalculationSettings from "./CalculationSettings";
import { calculations } from "./calculation-copy";
import { explainCopy } from "../../explain/copy";
import TaskTelegram from "./TaskTelegram";
import { breakIdentifiers } from "../../lib/format";
import { useRouterState } from "@tanstack/react-router";
import { ImportSettings, Dictionaries } from "../imports/Settings";
import { x14 } from "../../i18n/x14";
import Roles from "./Roles";
import { e13 } from "../../i18n/e13";
import { FormSection } from "../../ui/primitives";
import CustomFieldSettings from "./CustomFieldSettings";
import { q9 } from "../../i18n/q9";
import TaskTypes from "./TaskTypes";
import { k10 } from "../automation/copy";
import BusinessCalendar from "./BusinessCalendar";
import Synchronizations from "./Synchronizations";
import OnecStock from "./OnecStock";
import { useEffect, useState, type ReactNode } from "react";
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
import { t as autopilotCopy } from "../autopilot/copy";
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
import { Dialog } from "../../ui/overlays";
import { Tabs } from "../../ui/ContentTabs";
import {
  DateValue,
  Failure,
  State,
  Status,
  Table,
  Value,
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
import NotificationDigest from "./NotificationDigest";
import Streams from "./Streams";
import TelegramReport from "./TelegramReport";
import SystemDiagnostics from "./SystemDiagnostics";
import AIAdmin from "./AIAdmin";
import { isAdmin } from "./p18-model";
import { t as p18 } from "./p18-copy";
import "../supply/supply.css";
import CommitteeSettings from "./CommitteeSettings";
import { ak12 } from "../../i18n/ak12";

const key = ["platform", "settings"] as const;
export default function Settings({
  me,
  profile,
  openAutopilot,
}: {
  me: Me;
  profile: ReactNode;
  openAutopilot: () => void;
}) {
  const [tab, setTab] = useState<SettingsTab>(() => {
    const tab = (new URLSearchParams(location.search).get("tab") ||
      location.pathname.split("/")[2]) as SettingsTab;
    return availableTabs(me).includes(tab) ? tab : "profile";
  });
  const search = useRouterState({ select: (s) => s.location.searchStr });
  useEffect(() => {
    const value = new URLSearchParams(search).get("tab") as SettingsTab;
    if (availableTabs(me).includes(value)) setTab(value);
  }, [search, me]);
  return (
    <div className="p12-settings stack dashboard-gap">
      <div className="p12-tabs">
        <Tabs
          label={t.settings}
          value={tab}
          onChange={(v) => setTab(v as SettingsTab)}
          items={availableTabs(me).map((value) => ({
            value,
            label:
              value === "calculations" ? calculations.title : value === "attention" ? explainCopy.settings : value === "assortment-committee" ? ak12.title : value === "import" ? x14.title : value === "dictionaries" ? x14.dictionaries : value === "roles" ? e13.title : value === "task-types"
                ? k10.types
                : value === "fields"
                  ? q9.fields
                  : value === "system"
                    ? p18.system
                    : t.settingsTabs[value],
            content:
              tab === value ? (
                <div className="stack dashboard-gap" data-p12-settings={value}>
                  {value === "calculations" ? <CalculationSettings canSeeSync={me.permissions.includes("integrations.read")} /> : value === "attention" ? <AttentionThresholds /> : value === "assortment-committee" ? <CommitteeSettings /> : value === "import" ? <ImportSettings me={me} /> : value === "dictionaries" ? <Dictionaries me={me} /> : value === "roles" ? (<Roles />) : value === "task-types" ? (
                    <TaskTypes me={me} />
                  ) : value === "fields" ? (
                    <CustomFieldSettings me={me} />
                  ) : value === "profile" ? (
                    <Card title={t.settingsTabs.profile}>{profile}</Card>
                  ) : value === "calendar" ? (
                    <BusinessCalendar />
                  ) : value === "users" ? (
                    <Users me={me} />
                  ) : value === "integrations" ? (
                    <Integrations me={me} />
                  ) : value === "synchronizations" ? (
                    <Synchronizations me={me} />
                  ) : value === "onec" ? (
                    <OnecStock me={me} />
                  ) : value === "notifications" ? (
                    <Notifications me={me} />
                  ) : value === "audit" ? (
                    <Audit />
                  ) : value === "system" ? (
                    <SystemDiagnostics me={me} />
                  ) : value === "sessions" ? (
                    <Sessions />
                  ) : value === "ai" ? (
                    <AI me={me} />
                  ) : (
                    <Automation openAutopilot={openAutopilot} />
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
          <FormSection>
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
                {Object.entries(me.available_roles).map(([value, label]) => (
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
          </FormSection>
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
function Integrations({ me }: { me: Me }) {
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
        </Card>
      )}
      <Streams me={me} />
      {data && (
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
      )}
    </>
  );
}
function Notifications({ me }: { me: Me }) {
  const query = useQuery({
    queryKey: [...key, "notifications"],
    queryFn: ({ signal }) =>
      result(api.GET("/v3/settings/notifications", { signal })),
    staleTime: 60_000,
  });
  const data = query.data;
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
          <TaskTelegram />
          <NotificationDigest />
          {me.permissions.includes("team.write") && <TelegramReport />}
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
  const notificationClient = useQueryClient();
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
      void notificationClient.invalidateQueries({
        queryKey: ["platform", "notifications", "digest"],
      });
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
        <FormSection>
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
                    prefs.kinds?.includes(value as keyof typeof t.kinds) ??
                    false
                  }
                  onChange={(checked) =>
                    setPrefs({
                      ...prefs,
                      kinds: checked
                        ? [
                            ...(prefs.kinds ?? []),
                            value as keyof typeof t.kinds,
                          ]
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
        </FormSection>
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
                  {breakIdentifiers(text(r.text))}
                  <small>
                    {Array.isArray(r.facts)
                      ? breakIdentifiers(r.facts.map((f) => text(f)).join(" · "))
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
function AI({ me }: { me: Me }) {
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
          {isAdmin(me) ? <AIAdmin /> : <p className="muted">{p18.adminOnly}</p>}
        </>
      )}
    </>
  );
}
function Automation({ openAutopilot }: { openAutopilot: () => void }) {
  return (
    <Card title={t.settingsTabs.automation}>
      <p className="muted">{autopilotCopy.hint}</p>
      <Button onClick={openAutopilot}>{autopilotCopy.openAutopilot}</Button>
    </Card>
  );
}
