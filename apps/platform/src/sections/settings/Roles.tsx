import { ExplainValue } from "../../explain/ExplainValue";
import { countRequest } from "../../explain/operational";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { components } from "../../api/schema";
import { api } from "../../api/client";
import { e13 as t } from "../../i18n/e13";
import {
  Button,
  Card,
  Input,
  Select,
  Switch,
  Badge,
} from "../../ui/primitives";
import { Dialog } from "../../ui/overlays";
import { DateValue, Failure, State } from "../../ui/Operations";
import { sessionKey } from "../../shell/model";
import {
  accessLevel,
  changeLevel,
  overrides,
  type Role,
  type Level,
} from "./roles-model";
import "./roles.css";
const key = ["platform", "role-policies"];
type Catalog = components["schemas"]["RoleCatalog"];
type Preview = components["schemas"]["RolePreview"];
async function roleResult<T>(
  request: Promise<{ data?: T; error?: unknown; response: Response }>,
): Promise<T> {
  const { data, error, response } = await request;
  if (!response.ok || !data) {
    const detail =
      error && typeof error === "object" && "detail" in error
        ? error.detail
        : undefined;
    throw new Error(typeof detail === "string" ? detail : t.failed);
  }
  return data;
}
export default function Roles() {
  const [selected, setSelected] = useState<string>(),
    [tab, setTab] = useState("roles"),
    [creating, setCreating] = useState(false);
  const query = useQuery({
    queryKey: key,
    queryFn: () => roleResult(api.GET("/v3/settings/roles")),
  });
  const data = query.data;
  const role =
    data?.roles.find((r) => r.code === selected) ??
    data?.roles.find((r) => !r.archived);
  return (
    <div className="stack dashboard-gap e13-roles">
      <div className="e13-actions" role="group" aria-label={t.title}>
        <Button aria-pressed={tab === "roles"} onClick={() => setTab("roles")}>
          {t.title}
        </Button>
        <Button
          aria-pressed={tab === "history"}
          onClick={() => setTab("history")}
        >
          {t.history}
        </Button>
        {data?.can_write && (
          <Button variant="primary" onClick={() => setCreating(true)}>
            {t.newRole}
          </Button>
        )}
      </div>
      <State query={query} />
      {data && !data.can_write && <p className="muted">{t.readOnly}</p>}
      {tab === "history" ? (
        <History data={data} />
      ) : (
        data && (
          <div className="e13-layout">
            <aside className="e13-nav">
            <Card title={t.title}>
              <nav aria-label={t.select} className="e13-list">
                {(
                  [
                    [t.builtin, data.roles.filter((r) => r.builtin)],
                    [
                      t.custom,
                      data.roles.filter((r) => !r.builtin && !r.archived),
                    ],
                    [t.archive, data.roles.filter((r) => r.archived)],
                  ] as [string, Role[]][]
                ).map(
                  ([title, roles]) =>
                    roles.length > 0 && (
                      <div className="stack" key={title}>
                        <h3>{title}</h3>
                        {roles.map((r) => (
                          <Button
                            key={r.code}
                            variant="ghost"
                            aria-current={
                              r.code === role?.code ? "true" : undefined
                            }
                            className="e13-role-choice"
                            onClick={() => setSelected(r.code)}
                          >
                            <span>{r.label}</span>
                            <small>{t.people(r.people_count)}</small>
                            {r.changed && <Badge>{t.changed}</Badge>}
                          </Button>
                        ))}
                      </div>
                    ),
                )}
              </nav>
            </Card>
            </aside>
            {role && (
              <Editor
                key={`${role.code}:${role.version}`}
                role={role}
                data={data}
                refresh={() => void query.refetch()}
              />
            )}
          </div>
        )
      )}
      {data && (
        <NewRole
          open={creating}
          close={() => setCreating(false)}
          data={data}
          created={(code) => {
            setSelected(code);
            void query.refetch();
          }}
        />
      )}
    </div>
  );
}
function Editor({
  role,
  data,
  refresh,
}: {
  role: Role;
  data: Catalog;
  refresh: () => void;
}) {
  const client = useQueryClient();
  const [rights, setRights] = useState(role.permissions),
    [label, setLabel] = useState(role.label),
    [renaming, setRenaming] = useState(false);
  const [preview, setPreview] = useState<{ value: Preview; reset: boolean }>();
  const [error, setError] = useState<Error>();
  const can = data.can_write && !role.archived;
  const labels = Object.fromEntries(
    [
      ...data.areas.flatMap((a) => [
        { code: a.read, label: `${a.label}: ${t.read}` },
        { code: a.write, label: `${a.label}: ${t.write}` },
      ]),
      ...data.extra_permissions,
    ]
      .filter((r) => r.code)
      .map((r) => [r.code, r.label]),
  );
  const describe = (codes: string[]) =>
    codes.map((c) => labels[c] ?? t.sections[c] ?? c).join(", ");
  const update = (next: string[]) => {
    setRights(next);
    setPreview(undefined);
    setError(undefined);
  };
  const mutation = useMutation({
    mutationFn: async (
      action: "preview" | "reset-preview" | "save" | "archive" | "restore",
    ) => {
      setError(undefined);
      const params = { path: { code: role.code } };
      const body = {
        ...overrides(role.base_permissions, rights),
        label,
        version: role.version,
      };
      if (action === "preview" || action === "reset-preview") {
        const reset = action === "reset-preview";
        const value = await roleResult(
          api.POST("/v3/settings/roles/{code}/preview", {
            params: { ...params, query: { reset } },
            body,
          }),
        );
        setPreview({ value, reset });
        return;
      }
      if (action === "save" && preview) {
        if (preview.reset)
          await roleResult(
            api.POST("/v3/settings/roles/{code}/reset", {
              params,
              body: {
                version: role.version,
                preview_hash: preview.value.preview_hash,
              },
            }),
          );
        else
          await roleResult(
            api.PATCH("/v3/settings/roles/{code}", {
              params,
              body: { ...body, preview_hash: preview.value.preview_hash },
            }),
          );
      } else if (action === "archive")
        await roleResult(
          api.POST("/v3/settings/roles/{code}/archive", {
            params,
            body: { version: role.version },
          }),
        );
      else if (action === "restore")
        await roleResult(
          api.POST("/v3/settings/roles/{code}/restore", {
            params,
            body: { version: role.version },
          }),
        );
      setPreview(undefined);
      await Promise.all([
        client.invalidateQueries({ queryKey: key }),
        client.invalidateQueries({ queryKey: sessionKey }),
        client.invalidateQueries({ queryKey: ["platform", "team"] }),
      ]);
      refresh();
    },
    onError: (err: Error) => {
      setError(err);
      setPreview(undefined);
    },
  });
  const busy = mutation.isPending;
  return (
    <Card title={role.label}>
      <div className="stack dashboard-gap">
        <p className="muted">
          {t.basedOn}
          {role.base_label} · <ExplainValue request={countRequest("role_people", { role: role.code })}>
            {t.people(role.people_count)}
          </ExplainValue>
        </p>
        {renaming && can && (
          <Input
            label={t.name}
            value={label}
            maxLength={120}
            onChange={(e) => {
              setLabel(e.target.value);
              setPreview(undefined);
            }}
          />
        )}
        <div className="e13-matrix">
          {data.areas.map((area) => {
            const standard = accessLevel(role.base_permissions, area),
              level = accessLevel(rights, area);
            return (
              <fieldset className="e13-area" key={area.key}>
                <legend>
                  {area.label}
                  {level !== standard && (
                    <span
                      className="e13-dot"
                      title={t.standard + t[standard]}
                      aria-label={t.diff}
                    >
                      {" "}
                      ·
                    </span>
                  )}
                </legend>
                <div
                  className="e13-segments"
                  role="group"
                  aria-label={area.label}
                  title={t.standard + t[standard]}
                >
                  {(["none", "read", "write"] as Level[]).map((value) => (
                    <Button
                      key={value}
                      size="compact"
                      aria-pressed={level === value}
                      disabled={
                        !can ||
                        busy ||
                        (value === "read" && !area.read) ||
                        (value === "write" && !area.write)
                      }
                      onClick={() => update(changeLevel(rights, area, value))}
                    >
                      {t[value]}
                    </Button>
                  ))}
                </div>
              </fieldset>
            );
          })}
        </div>
        <h3>{t.extras}</h3>
        <div className="e13-extras">
          {data.extra_permissions.map((permission) => (
            <Switch
              key={permission.code}
              label={permission.label}
              checked={rights.includes(permission.code)}
              disabled={!can || busy}
              onChange={(checked) =>
                update(
                  checked
                    ? [...rights, permission.code]
                    : rights.filter((r) => r !== permission.code),
                )
              }
            />
          ))}
        </div>
        <p className="muted">{t.payroll}</p>
        {data.can_write && (
          <div className="e13-actions">
            {!role.archived && (
              <>
                <Button
                  disabled={busy || label.trim().length < 2}
                  onClick={() => mutation.mutate("preview")}
                >
                  {t.preview}
                </Button>
                <Button
                  variant="primary"
                  disabled={busy || !preview}
                  onClick={() => mutation.mutate("save")}
                >
                  {t.save}
                </Button>
                {role.builtin ? (
                  <Button
                    disabled={busy}
                    onClick={() => mutation.mutate("reset-preview")}
                  >
                    {t.reset}
                  </Button>
                ) : (
                  <>
                    <Button
                      disabled={busy}
                      onClick={() => setRenaming(!renaming)}
                    >
                      {t.rename}
                    </Button>
                    <Button
                      disabled={busy}
                      onClick={() => mutation.mutate("archive")}
                    >
                      {t.toArchive}
                    </Button>
                  </>
                )}
              </>
            )}
            {role.archived && (
              <Button
                disabled={busy}
                onClick={() => mutation.mutate("restore")}
              >
                {t.restore}
              </Button>
            )}
          </div>
        )}
        <Failure error={error} />
        {preview && (
          <section
            className="stack e13-preview"
            aria-label={t.previewTitle}
            aria-live="polite"
          >
            <h3>{preview.reset ? t.resetPreview : t.previewTitle}</h3>
            <p>
              {t.added}: {describe(preview.value.added) || t.noChanges}
            </p>
            <p>
              {t.removed}: {describe(preview.value.removed) || t.noChanges}
            </p>
            {preview.value.people.length ? (
              preview.value.people.map((person) => (
                <article key={person.id} className="e13-person-diff">
                  <strong>{person.name}</strong>
                  {!person.active && <Badge>{t.inactive}</Badge>}
                  <p>
                    {t.added}: {describe(person.added) || t.noChanges}
                  </p>
                  <p>
                    {t.removed}: {describe(person.removed) || t.noChanges}
                  </p>
                  {person.opened_sections.length > 0 && (
                    <p>
                      {t.opened}: {describe(person.opened_sections)}
                    </p>
                  )}
                  {person.closed_sections.length > 0 && (
                    <p>
                      {t.closed}: {describe(person.closed_sections)}
                    </p>
                  )}
                </article>
              ))
            ) : (
              <p>{t.noPeople}</p>
            )}
          </section>
        )}
      </div>
    </Card>
  );
}
function NewRole({
  open,
  close,
  data,
  created,
}: {
  open: boolean;
  close: () => void;
  data: Catalog;
  created: (code: string) => void;
}) {
  const [label, setLabel] = useState(""),
    [base, setBase] = useState("head");
  const mutation = useMutation({
    mutationFn: () =>
      roleResult(
        api.POST("/v3/settings/roles", { body: { label, base_role: base } }),
      ),
    onSuccess: (role) => {
      created(role.code);
      close();
      setLabel("");
    },
  });
  return (
    <Dialog
      open={open}
      onOpenChange={(value) => {
        if (!value) close();
      }}
      title={t.newRole}
      description={t.payroll}
    >
      <form
        className="stack dashboard-gap"
        onSubmit={(e) => {
          e.preventDefault();
          mutation.mutate();
        }}
      >
        <Input
          label={t.name}
          value={label}
          maxLength={120}
          minLength={2}
          required
          onChange={(e) => setLabel(e.target.value)}
        />
        <Select
          label={t.base}
          value={base}
          options={data.roles
            .filter((r) => r.builtin)
            .map((r) => ({ value: r.code, label: r.label }))}
          onChange={setBase}
        />
        <Failure error={mutation.error} />
        <Button
          type="submit"
          variant="primary"
          disabled={mutation.isPending || label.trim().length < 2}
        >
          {t.create}
        </Button>
      </form>
    </Dialog>
  );
}
function History({ data }: { data?: Catalog }) {
  const labels = Object.fromEntries(
    [
      ...(data?.areas ?? []).flatMap((a) => [
        { code: a.read, label: `${a.label}: ${t.read}` },
        { code: a.write, label: `${a.label}: ${t.write}` },
      ]),
      ...(data?.extra_permissions ?? []),
    ].map((p) => [p.code, p.label]),
  );
  const describe = (codes: string[]) =>
    codes.map((code) => labels[code] ?? code).join(", ");
  const query = useQuery({
    queryKey: [...key, "history"],
    queryFn: () => roleResult(api.GET("/v3/settings/roles/history")),
  });
  return (
    <Card title={t.history}>
      <State query={query} />
      {query.data?.items.length === 0 && <p className="muted">{t.noHistory}</p>}
      <div className="stack dashboard-gap">
        {query.data?.items.map((item) => (
          <article key={item.id} className="e13-person-diff">
            <strong>
              {item.label} · {t.operations[item.operation] ?? item.operation}
            </strong>
            <p>
              <DateValue value={item.at} time /> · {item.actor_name}
            </p>
            <p>
              {t.added}: {describe(item.added) || t.noChanges}
            </p>
            <p>
              {t.removed}: {describe(item.removed) || t.noChanges}
            </p>
          </article>
        ))}
      </div>
    </Card>
  );
}
