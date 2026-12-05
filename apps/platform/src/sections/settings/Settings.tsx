import AttentionThresholds from "./AttentionThresholds";
import CalculationSettings from "./CalculationSettings";
import DisplayPreferences from "./DisplayPreferences";
import TaskTelegram from "./TaskTelegram";
import { breakIdentifiers } from "../../lib/format";
import { useAddressTab } from "../../experience/Navigation";
import { useScreenActive, useScreenAddress } from "../../experience/address";
import { availableSettingsGroups, type SettingsTab } from "./groups";
import "./settings-navigation.css";
import { ImportSettings, Dictionaries } from "../imports/Settings";
import Roles from "./Roles";
import { FormSection } from "../../ui/primitives";
import CustomFieldSettings from "./CustomFieldSettings";
import TaskTypes from "./TaskTypes";
import BusinessCalendar from "./BusinessCalendar";
import Synchronizations from "./Synchronizations";
import OnecStock from "./OnecStock";
import { useEffect, useRef, useState, type ReactNode } from "react";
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
  Tooltip,
} from "../../ui/primitives";
import { Dialog } from "../../ui/overlays";
import {
  DateValue,
  Failure,
  State,
  Status,
  Table,
  Value,
  numeric,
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
  type User,
} from "./model";
import NotificationDigest from "./NotificationDigest";
import Streams from "./Streams";
import { ConnectionOwner } from "./ConnectionRequests";
import { Freshness } from "./Freshness";
import TelegramReport from "./TelegramReport";
import SystemDiagnostics from "./SystemDiagnostics";
import { PlatformHealth } from "./PlatformHealth";
import AIAdmin, { useAISettingsTasks } from "./AIAdmin";
import { aiSettings as a, webPush } from "../../i18n/terms";
import SiteSettings from "./SiteSettings";
import ExternalAccess from "./ExternalAccess";
import PushSettings from "./PushSettings";
import { isAdmin } from "./p18-model";
import "../supply/supply.css";
import CommitteeSettings from "./CommitteeSettings";

const key = ["platform", "settings"] as const;
export default function Settings({
  me,
  profile,
  go,
}: {
  me: Me;
  profile: ReactNode;
  go: (path: string) => void;
}) {
  const groups = availableSettingsGroups(me);
  const active = useScreenActive();
  const [tab] = useAddressTab(availableTabs(me, true), "profile");
  const visible = groups.some(({ tabs }) => tabs.some(([value]) => value === tab));
  const content = {
    profile: <Profile overview={profile} />,
    notifications: <Notifications me={me} />,
    users: <Users me={me} />,
    roles: <Roles />,
    audit: <Audit />,
    integrations: <Integrations me={me} />,
    synchronizations: <Synchronizations me={me} />,
    onec: <OnecStock me={me} />,
    site: <SiteSettings me={me} />,
    "external-access": active && visible ? <ExternalAccess permissions={me.permissions} /> : null,
    import: <ImportSettings me={me} />,
    calculations: <CalculationSettings />,
    attention: <AttentionThresholds />,
    dictionaries: <Dictionaries me={me} />,
    fields: <CustomFieldSettings me={me} />,
    calendar: <BusinessCalendar />,
    "task-types": <TaskTypes me={me} />,
    "assortment-committee": <CommitteeSettings />,
    automation: null,
    ai: <AI me={me} />,
    system: <>
      {me.permissions.includes("system_health.read") && <PlatformHealth />}
      {me.permissions.includes("audit.read") && <SystemDiagnostics me={me} />}
    </>,
  } satisfies Record<SettingsTab, ReactNode>;
  const select = (value: SettingsTab) => {
    if (value === "automation") go("/autopilot?tab=rules");
    else go(`/settings?tab=${value}`);
  };
  return (
    <div className="p12-settings settings-layout">
      <nav className="settings-nav" aria-label={t.settingsSection}>
        {groups.map((group) => (
          <section key={group.title}>
            <h2>{group.title}</h2>
            {group.tabs.map(([value, label]) => (
              <a key={value}
                href={value === "automation" ? "/autopilot?tab=rules" : `/settings?tab=${value}`}
                aria-current={value === tab ? "page" : undefined}
                onClick={(event) => {
                  if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
                  event.preventDefault();
                  select(value);
                }}
              >{label}</a>
            ))}
          </section>
        ))}
      </nav>
      <label className="settings-mobile">
        {t.settingsSection}
        <select className="select" value={visible ? tab : ""} onChange={(event) => select(event.target.value as SettingsTab)}>
          {!visible && <option value="" disabled>{t.chooseSettingsSection}</option>}
          {groups.map((group) => (
            <optgroup key={group.title} label={group.title}>
              {group.tabs.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </optgroup>
          ))}
        </select>
      </label>
      <div className="stack dashboard-gap" data-p12-settings={tab}>{content[tab]}</div>
    </div>
  );
}

function Profile({ overview }: { overview: ReactNode }) {
  const anchor = new URL(useScreenAddress(), "https://platform.invalid").hash;
  const active = useScreenActive();
  const sessions = useRef<HTMLElement>(null);
  useEffect(() => {
    if (!active || anchor !== "#settings-sessions") return;
    sessions.current?.focus({ preventScroll: true });
    sessions.current?.scrollIntoView({ block: "start" });
  }, [active, anchor]);
  return <>
    <Card title={t.settingsTabs.profile}>{overview}</Card>
    <DisplayPreferences />
    <section ref={sessions} id="settings-sessions" tabIndex={-1}>
      <Sessions />
    </section>
  </>;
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
            headings={[t.person, t.login, t.employeeRole, t.status, t.what]}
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
                    {(["roles", "reset", "active"] as const).map((kind) => {
                      const reason = save.isPending ? t.userSavePending
                        : kind !== "roles" && user.subject === me.id ? t.userOwnAction
                        : kind === "reset" && !user.active ? t.userInactiveReset
                        : undefined;
                      const button = (
                        <Button key={kind} size="compact" aria-disabled={!!reason}
                          onClick={() => {
                            if (reason) return;
                            save.reset();
                            setRoles(user.roles);
                            setAction({ user, kind });
                          }}
                        >
                          {kind === "roles" ? t.changeRoles
                            : kind === "reset" ? t.reset
                            : user.active ? t.disable : t.enable}
                        </Button>
                      );
                      return reason ? <Tooltip key={kind} text={reason}>{button}</Tooltip> : button;
                    })}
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
                <legend>{t.employeeRole}</legend>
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
      {data?.connection_owner && <ConnectionOwner
        key={data.connection_owner.version}
        owner={data.connection_owner}
        canWrite={me.permissions.includes("integrations.write")}
      />}
      {data && <Freshness data={data} />}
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
      <Streams me={me} integrations={data} />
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
          <PushSettings key={me.id} subject={me.id} />
          <TaskTelegram />
          <NotificationForm
            key={text(data.preferences.version)}
            initial={notificationPrefs(data.preferences)}
            refresh={() => void query.refetch()}
          />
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
            <p className="muted">{t.notificationKindsHint}</p>
            {Object.entries(t.kinds).map(([value, label]) => (
              <label key={value}>
                <Checkbox
                  label={value === "system.health" ? webPush.healthCategory : label}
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
                {value === "system.health" ? webPush.healthCategory : label}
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
  const [area, setArea] = useState("all"),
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
              area: area === "all" ? undefined : area,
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
            { value: "all", label: t.allAreas },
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
                  <DateValue value={r.at} time zone="Europe/Moscow" />
                </td>
                <td>{text(r.who)}</td>
                <td>
                  {breakIdentifiers(text(r.text))}
                  {Array.isArray(r.facts) && r.facts.length > 0 && (
                    <small className="block">
                      {breakIdentifiers(r.facts.map((f) => text(f)).join(" · "))}
                    </small>
                  )}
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
                <DateValue value={r.expires_at} time zone="Europe/Moscow" />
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
  const tasks = useAISettingsTasks();
  const taskLabels = new Map(tasks.data?.tasks.map((task) => [task.code, task.label]));
  return (
    <>
      <AIAdmin editable={isAdmin(me)} limits={data && (
          <div className="kpi-grid">
            <Kpi
              hint={a.readOnly}
              label={a.slots}
              value={<Value value={data.slots} />}
            />
            <Kpi
              hint={a.readOnly}
              label={a.dailyLimit}
              value={<Value value={data.daily_limit} />}
            />
          </div>
      )} />
      <State query={query} />
      {data && (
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
                  a.taskType,
                  t.status,
                  t.created,
                  t.finished,
                  a.retries,
                ]}
              >
                {data.queue.map((r) => (
                  <tr key={text(r.id)}>
                    <th scope="row">{taskLabels.get(text(r.task_code, "")) ?? a.unknownTask}</th>
                    <td>
                      <Status value={r.status} />
                    </td>
                    <td>
                      <DateValue value={r.created_at} time zone="Europe/Moscow" />
                    </td>
                    <td>
                      <DateValue value={r.finished_at} time zone="Europe/Moscow" />
                    </td>
                    <td>
                      <Value value={Math.max(0, (numeric(r.attempts) ?? 0) - 1)} />
                    </td>
                  </tr>
                ))}
              </Table>
            ) : (
              <EmptyState title={t.empty} reason={t.queue} />
            )}
          </Card>
      )}
    </>
  );
}
