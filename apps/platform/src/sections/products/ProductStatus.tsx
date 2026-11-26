import { FieldHelp } from "../../help/FieldHelp";
import { fieldHelp } from "../../help/field-copy";
import { useState } from "react";
import { Pause } from "lucide-react";
import type { Me } from "../../shell/model";
import { Badge, Button, Card, Select, Textarea } from "../../ui/primitives";
import { Dialog } from "../../ui/overlays";
import PeriodPicker from "../../ui/PeriodPicker";
import { QueryState } from "../../shell/Screens";
import { date } from "../../lib/format";
import { p } from "./copy";
import { s } from "./status-copy";
import {
  useStatusChange,
  useStatusHistory,
  useStatusReasons,
} from "./status-api";
import {
  canChangeStatus,
  isOff,
  moscowToday,
  quickDate,
  validateStatus,
  type StatusForm,
  type Target,
} from "./status-model";
import type { Product } from "./model";
import "./status.css";

export function StatusBadge({
  product,
  reason,
}: {
  product: Pick<
    Product,
    "status" | "resume_on" | "status_reason" | "is_component"
  >;
  reason?: string | null;
}) {
  const label =
    product.status === "paused"
      ? `${product.resume_on ? `${s.pauseUntil} ${date(product.resume_on)}` : p.statuses.paused}`
      : product.is_component
        ? p.statuses.component
        : (p.statuses[product.status as keyof typeof p.statuses] ??
          product.status);
  return (
    <span
      className={`sku-status sku-status-${product.status}`}
      title={reason || undefined}
    >
      <Badge>
        {product.status === "paused" && <Pause size={12} aria-hidden="true" />}
        {label}
      </Badge>
    </span>
  );
}

export function SwitchOffDialog({
  targets,
  me,
  close,
  initial,
}: {
  targets: Target[];
  me: Me;
  close: () => void;
  initial?: Partial<StatusForm>;
}) {
  const change = useStatusChange();
  if (!canChangeStatus(me.permissions)) return null;
  return (
    <Dialog
      open
      onOpenChange={(open) => {
        if (!open && !change.isPending) close();
      }}
      title={s.title}
      description={
        targets.length === 1 ? targets[0].name : s.count(targets.length)
      }
    >
      <SwitchOffForm
        targets={targets}
        me={me}
        close={close}
        initial={initial}
        change={change}
      />
    </Dialog>
  );
}
function nextDay(days: number) {
  const value = new Date(moscowToday() + "T00:00:00Z");
  value.setUTCDate(value.getUTCDate() + days);
  return value.toISOString().slice(0, 10);
}
function SwitchOffForm({
  targets,
  me,
  close,
  initial,
  change,
}: {
  targets: Target[];
  me: Me;
  close: () => void;
  initial?: Partial<StatusForm>;
  change: ReturnType<typeof useStatusChange>;
}) {
  const reasons = useStatusReasons(me);
  const [form, setForm] = useState<StatusForm>({
    status: "paused",
    reason: "season",
    note: "",
    resume_on: "",
    ...initial,
  });
  const [error, setError] = useState<string | null>(null);
  if (!canChangeStatus(me.permissions)) return null;
  const patch = (value: Partial<StatusForm>) => {
    setForm({ ...form, ...value });
    setError(null);
  };
  return (
    <form
      className="stack sku-switch-form"
      noValidate
      onSubmit={(event) => {
        event.preventDefault();
        if (change.isPending) return;
        const invalid =
          targets.length < 1 || targets.length > 200
            ? s.limit
            : validateStatus(form, reasons.data?.map((r) => r.id) ?? []) ||
              (event.currentTarget.querySelector(
                '.period-date input[aria-invalid="true"]',
              )
                ? s.invalidDate
                : null);
        setError(invalid);
        if (invalid || !reasons.data) return;
        change.mutate(
          {
            ids: targets.map((target) => target.id),
            status: form.status,
            reason: form.reason,
            note: form.note.trim() || null,
            resume_on: form.status === "paused" ? form.resume_on || null : null,
          },
          { onSuccess: close },
        );
      }}
    >
      <fieldset disabled={change.isPending} className="stack">
        <Select
          label={s.mode}
          value={form.status}
          onChange={(status) =>
            patch({
              status: status as StatusForm["status"],
              reason: status === "paused" ? "season" : "discontinued",
              resume_on: "",
            })
          }
          options={[
            { value: "paused", label: s.pause },
            { value: "archived", label: s.archive },
          ]}
        />
        <QueryState
          pending={reasons.isPending}
          error={reasons.error}
          retry={() => void reasons.refetch()}
        />
        <Select
          label={s.reason} labelAside={<FieldHelp title={s.reason} text={fieldHelp.pauseReason} />}
          value={reasons.data?.some(row => row.id === form.reason) ? form.reason : "__choose"}
          onChange={(reason) => {
            const choice = reasons.data?.find(row => row.id === reason);
            const status = choice?.action ?? form.status;
            const resume_on = status === "paused" && choice?.resume_days != null
              ? nextDay(choice.resume_days) : status === "paused" ? form.resume_on : "";
            patch({ status, reason: choice?.id ?? "", resume_on });
          }}
          options={[
            { value: "__choose", label: s.chooseReason },
            ...(reasons.data?.map((r) => ({ value: r.id, label: r.label })) ??
              []),
          ]}
        />
        <Textarea
          label={s.note}
          hint={s.noteHint}
          maxLength={500}
          required={form.reason === "other"}
          value={form.note}
          onChange={(event) => patch({ note: event.target.value })}
        />
        {form.status === "paused" && (
          <>
            <PeriodPicker
              label={s.resume}
              mode="date"
              min={moscowToday()}
              value={form.resume_on}
              onChange={(resume_on) => patch({ resume_on })}
            />
            <div className="field-label-with-help"><small className="muted">{s.resumeHint}</small><FieldHelp title={s.resume} text={fieldHelp.resumeDate} /></div>
            <div className="sku-quick-dates">
              {s.quick.map((label, i) => (
                <Button
                  type="button"
                  key={label}
                  size="compact"
                  onClick={() => patch({ resume_on: quickDate(i) })}
                >
                  {label}
                </Button>
              ))}
            </div>
          </>
        )}
      </fieldset>
      <section className="sku-consequences" aria-label={s.effects}>
        <h3>{s.effects}</h3>
        {s.consequences.map((text) => (
          <p key={text}>{text}</p>
        ))}
        <p className="muted">{s.undoHint}</p>
      </section>
      {(error || change.error) && (
        <p role="alert">{error || change.error?.message}</p>
      )}
      <div className="sku-dialog-actions">
        <Button type="button" onClick={close} disabled={change.isPending}>
          {s.cancel}
        </Button>
        <Button
          type="submit"
          variant="primary"
          disabled={
            change.isPending ||
            !reasons.data ||
            targets.length < 1 ||
            targets.length > 200
          }
        >
          {s.submit(targets.length)}
        </Button>
      </div>
      {targets.length > 200 && <p role="alert">{s.limit}</p>}
    </form>
  );
}

export function RestoreDialog({
  targets,
  me,
  close,
}: {
  targets: Target[];
  me: Me;
  close: () => void;
}) {
  const change = useStatusChange();
  if (!canChangeStatus(me.permissions)) return null;
  return (
    <Dialog
      open
      onOpenChange={(open) => {
        if (!open && !change.isPending) close();
      }}
      title={s.restore}
      description={s.count(targets.length)}
    >
      <p>{s.restoreHint}</p>
      {change.error && <p role="alert">{change.error.message}</p>}
      {targets.length > 200 && <p role="alert">{s.limit}</p>}
      <div className="sku-dialog-actions">
        <Button disabled={change.isPending} onClick={close}>
          {s.cancel}
        </Button>
        <Button
          variant="primary"
          disabled={
            change.isPending || targets.length < 1 || targets.length > 200
          }
          onClick={() =>
            change.mutate(
              { ids: targets.map((target) => target.id), status: "active" },
              { onSuccess: close },
            )
          }
        >
          {s.restore}
        </Button>
      </div>
    </Dialog>
  );
}

export function StatusActions({ target, me }: { target: Target; me: Me }) {
  const [mode, setMode] = useState<"off" | "restore" | "extend" | null>(null);
  if (!canChangeStatus(me.permissions)) return null;
  return (
    <>
      <Button
        type="button"
        onClick={() => setMode(isOff(target.status ?? "") ? "restore" : "off")}
      >
        {isOff(target.status ?? "") ? s.restore : s.disable}
      </Button>
      {target.status === "paused" && (
        <Button type="button" variant="ghost" onClick={() => setMode("extend")}>
          {s.extend}
        </Button>
      )}
      {mode === "off" && (
        <SwitchOffDialog
          targets={[target]}
          me={me}
          close={() => setMode(null)}
        />
      )}
      {mode === "restore" && (
        <RestoreDialog targets={[target]} me={me} close={() => setMode(null)} />
      )}
      {mode === "extend" && (
        <ExtendPauseDialog
          target={target}
          me={me}
          close={() => setMode(null)}
        />
      )}
    </>
  );
}

export function ExtendPauseDialog({
  target,
  me,
  close,
}: {
  target: Target;
  me: Me;
  close: () => void;
}) {
  const history = useStatusHistory(target.id, me);
  const change = useStatusChange();
  if (!canChangeStatus(me.permissions)) return null;
  return (
    <Dialog
      open
      onOpenChange={(open) => {
        if (!open && !change.isPending) close();
      }}
      title={s.title}
      description={target.name}
    >
      <div className="sku-switch-form">
        <QueryState
          pending={history.isPending}
          error={history.error}
          retry={() => void history.refetch()}
        />
        {history.data && (
          <SwitchOffForm
            targets={[target]}
            me={me}
            close={close}
            change={change}
            initial={{
              status: "paused",
              reason: history.data.current.reason ?? "season",
              note: history.data.current.note ?? "",
              resume_on: quickDate(
                0,
                history.data.current.resume_on &&
                  history.data.current.resume_on > moscowToday()
                  ? history.data.current.resume_on
                  : moscowToday(),
              ),
            }}
          />
        )}
      </div>
    </Dialog>
  );
}

export function StatusHistory({ id, me }: { id: string; me: Me }) {
  const history = useStatusHistory(id, me);
  return (
    <Card title={s.history}>
      <QueryState
        pending={history.isPending}
        error={history.error}
        retry={() => void history.refetch()}
      />
      {history.data &&
        (history.data.items.length ? (
          <ol className="sku-history">
            {history.data.items.map((item, i) => (
              <li key={`${item.at}:${i}`}>
                <div className="sku-history-meta">
                  <time dateTime={item.at}>
                    {new Intl.DateTimeFormat("ru-RU", {
                      dateStyle: "short",
                      timeStyle: "short",
                      timeZone: "Europe/Moscow",
                    }).format(
                      new Date(
                        item.at.endsWith("Z") || /[+-]\d\d:\d\d$/.test(item.at)
                          ? item.at
                          : item.at + "Z",
                      ),
                    )}
                  </time>
                  <span>{item.actor}</span>
                </div>
                <strong>
                  {item.from_label} → {item.to_label}
                </strong>
                <p>
                  {[
                    item.reason_label,
                    item.note,
                    item.resume_on
                      ? `${s.resume} ${date(item.resume_on)}`
                      : null,
                  ]
                    .filter(Boolean)
                    .join(" · ")}
                </p>
              </li>
            ))}
          </ol>
        ) : (
          <p className="muted">{s.historyEmpty}</p>
        ))}
    </Card>
  );
}

export function PauseBanner({
  product,
  reason,
}: {
  product: Product;
  reason?: string | null;
}) {
  return product.status === "paused" ? (
    <p className="sku-pause-banner">
      {[
        product.resume_on
          ? `${s.bannerUntil} ${date(product.resume_on)}`
          : s.paused,
        reason,
        product.status_note,
      ]
        .filter(Boolean)
        .join(" · ")}
    </p>
  ) : null;
}
