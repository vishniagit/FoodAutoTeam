import { RepeatFields, type Repeat } from "./RepeatFields";
import { effectiveRoles } from "../../shell/model";
import { announceTaskCreated } from "./created";
import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { api } from "../../api/client";
import { result, type Me } from "../../shell/model";
import { compactCopy as t } from "./copy";
import { parseQuick, type Person } from "./quick-parser";
import { tasksKey } from "./queries";
import { useCompanyTypes, typeDefaults } from "../automation/data";
import { k10 } from "../automation/copy";
import { Button, Input, Select } from "../../ui/primitives";
import { State } from "../../ui/Operations";
import "../automation/k10.css";
export function QuickCreate({
  me,
  people,
  pending = false,
  initialTitle = "",
  skuId,
  onCreated,
}: {
  me: Me;
  people: Person[];
  pending?: boolean;
  initialTitle?: string;
  skuId?: string;
  onCreated?: () => void;
}) {
  const [value, setValue] = useState(initialTitle),
    [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  const client = useQueryClient();
  const types = useCompanyTypes();
  const [typeCode, setTypeCode] = useState(""),
    [overrides, setOverrides] = useState<{
      role?: string;
      priority?: "normal" | "high";
      due_on?: string;
    }>({});
  const code = value.match(/[#$]([^\s]+)/)?.[1] ?? "";
  const products = useQuery({
    queryKey: [...tasksKey, "quick-products", code],
    enabled: !!code,
    queryFn: () =>
      result(
        api.GET("/v3/products", { params: { query: { q: code, limit: 30 } } }),
      ),
  });
  const [repeat, setRepeat] = useState<Repeat | null | undefined>(undefined);
  const parsed = parseQuick(value, people, products.data?.items ?? []);
  const type = types.data?.items.find((type) => type.code === typeCode),
    defaults = typeDefaults(type);
  const role =
    overrides.role ??
    parsed.assignee?.roles?.[0] ??
    (defaults.role || effectiveRoles(me)[0]);
  const priority =
    overrides.priority ??
    (parsed.tokens.some((token) => token.kind === "priority")
      ? parsed.priority
      : defaults.priority);
  const due_on = overrides.due_on ?? parsed.due_on ?? defaults.due_on;
  return (
    <form
      className="p31-quick"
      onSubmit={(e) => {
        e.preventDefault();
        if (busy || pending || !value.trim()) return;
        if (parsed.errors.length || parsed.title.length < 3) {
          setError(parsed.errors.join(" · ") || t.untitled);
          return;
        }
        setBusy(true);
        setError("");
        const own = people.find((p) => p.is_self && p.roles?.includes(role));
        if (parsed.assignee && !parsed.assignee.roles?.includes(role)) {
          setError(k10.invalidType);
          setBusy(false);
          return;
        }
        void result(
          api.POST("/v3/tasks", {
            body: {
              repeat: (repeat === undefined ? parsed.repeat : repeat)
                ? {
                    ...(repeat === undefined ? parsed.repeat! : repeat!),
                    title: parsed.title,
                    role,
                    priority,
                    assignee_id: parsed.assignee?.id ?? own?.id ?? null,
                    sku_id: skuId ?? parsed.product?.id ?? null,
                    due_days: 0,
                    active: true,
                    move_to_workday: false,
                    interval_days:
                      (repeat === undefined
                        ? parsed.repeat?.interval_days
                        : repeat?.interval_days) ?? 1,
                  }
                : null,
              title: parsed.title,
              due_on: due_on || null,
              role,
              priority,
              type_code: typeCode || null,
              labels: parsed.labels,
              assignee_id: parsed.assignee?.id ?? own?.id ?? null,
              sku_id: skuId ?? parsed.product?.id ?? null,
            },
          }),
        )
          .then(async (task) => {
            setValue("");
            setRepeat(undefined);
            await announceTaskCreated(client, task);
            onCreated?.();
          })
          .catch(() => setError(t.failed))
          .finally(() => setBusy(false));
      }}
    >
      <div className="p31-quick-line">
        <Plus size={16} aria-hidden="true" />
        <input
          data-task-quick
          aria-label={t.quick}
          placeholder={t.quick}
          value={value}
          maxLength={500}
          disabled={busy || pending}
          onChange={(e) => {
            setValue(e.target.value);
            setError("");
          }}
          list="p31-people"
          autoComplete="off"
        />
        <kbd>N</kbd>
      </div>
      <div className="k10-quick-fields">
        <Select
          label={k10.type}
          value={typeCode || "none"}
          disabled={busy || !types.data}
          options={[
            { value: "none", label: k10.noType },
            ...(types.data?.items ?? [])
              .filter(
                (type) =>
                  me.permissions.includes("team.write") ||
                  effectiveRoles(me).includes(type.role),
              )
              .map((type) => ({ value: type.code, label: type.name })),
          ]}
          onChange={(code) => {
            setTypeCode(code === "none" ? "" : code);
            setOverrides({});
          }}
        />
        {(typeCode || value) && (
          <>
            <Select
              label={k10.role}
              value={role}
              disabled={busy}
              options={(me.permissions.includes("team.write")
                ? Object.keys(me.available_roles)
                : effectiveRoles(me)
              ).map((role) => ({
                value: role,
                label: me.available_roles[role] || role,
              }))}
              onChange={(role) => setOverrides({ ...overrides, role })}
            />
            <Select
              label={k10.priority}
              value={priority}
              disabled={busy}
              options={Object.entries(k10.priorities).map(([value, label]) => ({
                value,
                label,
              }))}
              onChange={(priority) =>
                setOverrides({
                  ...overrides,
                  priority: priority as "normal" | "high",
                })
              }
            />
            <Input
              label={k10.due}
              type="date"
              value={due_on}
              disabled={busy}
              onChange={(e) =>
                setOverrides({ ...overrides, due_on: e.target.value })
              }
            />
            <RepeatFields
              value={repeat === undefined ? parsed.repeat : repeat}
              change={setRepeat}
              disabled={busy}
            />
            <Button type="submit" disabled={busy || pending || !value.trim()}>
              {k10.add}
            </Button>
          </>
        )}
      </div>
      <State query={types} />
      <datalist id="p31-people">
        {people.map((p) => (
          <option
            key={p.id}
            value={value.replace(/@[^\s]*$/, "@" + p.name.split(" ")[0])}
          >
            {p.name}
          </option>
        ))}
      </datalist>
      {!value && <small className="muted">{t.quickHint}</small>}
      {value && (
        <div className="p31-preview" aria-live="polite">
          {parsed.tokens.map((token) => (
            <span className="p31-chip" key={token.start} title={token.text}>
              {token.label}
            </span>
          ))}
          <small className="muted">{t.quickHint}</small>
        </div>
      )}
      {error && <p role="alert">{error}</p>}
    </form>
  );
}
