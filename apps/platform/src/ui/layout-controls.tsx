import { NavIcon } from "./NavIcon";
import { msg } from "../i18n/ru";
import { type ReactNode, type CSSProperties } from "react";
import * as SparkPopover from "@radix-ui/react-popover";
import { Package, Plus } from "lucide-react";
import { usePhoneLayout } from "./usePhoneLayout";
import { Button } from "./primitives";
import { Input, Select } from "./form-fields";

export function EmptyState({
  title = msg("poka_nichego_net"),
  reason,
  action,
}: {
  title?: string;
  reason: string;
  action?: ReactNode;
}) {
  return (
    <div className="empty">
      <Package size={28} aria-hidden="true" />
      <h2>{title}</h2>
      <p>{reason}</p>
      {action}
    </div>
  );
}

export function Skeleton({ rows = 3 }: { rows?: number }) {
  return (
    <div className="skeleton-wrap" role="status" aria-label={msg("zagruzka")}>
      {Array.from({ length: rows }, (_, i) => (
        <div key={i} className="skeleton" />
      ))}
    </div>
  );
}

export function JobProgress({
  label,
  value,
  state = "running",
}: {
  label: string;
  value: number;
  state?: "running" | "error" | "done" | "queued";
}) {
  const text = {
    running: msg("v_rabote"),
    error: msg("oshibka_povtor_vruchnuyu"),
    done: msg("gotovo"),
    queued: msg("v_ocheredi"),
  }[state];
  return (
    <div className="job">
      <div className="row-between">
        <span>{label}</span>
        <small>{text}</small>
      </div>
      <progress aria-label={label} value={value} max={100} />
      <small className="muted">{value}%</small>
    </div>
  );
}

export function PeriodPicker({
  includePrevious = false,
  value,
  onChange,
}: {
  value: string;
  includePrevious?: boolean;
  onChange: (value: string) => void;
}) {
  return (
    <Select
      label={msg("period")}
      value={value}
      onChange={onChange}
      options={[
        ...(includePrevious ? [{ value: "sep", label: msg("september") }] : []),
        { value: "oct", label: msg("oktyabr_2026") },
        { value: "nov", label: msg("noyabr_2026") },
      ]}
    />
  );
}

export function DatePicker({
  value,
  onChange,
}: {
  value: string;
  onChange: (v: string) => void;
}) {
  return (
    <Input
      label={msg("srok")}
      type="date"
      value={value}
      onChange={(e) => onChange(e.target.value)}
    />
  );
}

export function Separator() {
  return <hr className="separator" />;
}

export function Metric({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div className="metric">
      <span className="muted">{label}</span>
      <strong>{value}</strong>
    </div>
  );
}

export function FilterChip({
  active,
  children,
  onClick,
}: {
  active: boolean;
  children: ReactNode;
  onClick: () => void;
}) {
  return (
    <button
      className={`filter-chip ${active ? "active" : ""}`}
      aria-pressed={active}
      onClick={onClick}
    >
      {children}
    </button>
  );
}

export function PageHeader({
  title,
  subtitle,
  action,
  level = 1,
  section,
  truncateTitle,
}: {
  title: string;
  subtitle: string;
  action?: ReactNode;
  level?: 1 | 2;
  section?: string;
  truncateTitle?: boolean;
}) {
  const Heading = level === 1 ? "h1" : "h2";
  return (
    <header className="page-header" data-level={level}>
      <div>
        <Heading>
          {level === 1 && (
            <NavIcon
              id={section || location.pathname.split("/")[1] || "home"}
              size={28}
            />
          )}
          {truncateTitle ? <TruncatedPageTitle title={title} /> : title}
        </Heading>
        {subtitle && <p>{subtitle}</p>}
      </div>
      <div className="page-header-actions">
        {action}
        {/* H17: ScreenLayout puts «Настроить экран» here — one page action. */}
        <span data-layout-slot="" />
      </div>
    </header>
  );
}

function TruncatedPageTitle({ title }: { title: string }) {
  const phone = usePhoneLayout();
  if (!phone) return <span title={title}>{title}</span>;
  return <SparkPopover.Root>
    <SparkPopover.Trigger className="page-header-title" title={title}>{title}</SparkPopover.Trigger>
    <SparkPopover.Portal>
      <SparkPopover.Content className="popover" sideOffset={8} collisionPadding={12} aria-label={title}>
        {title}
      </SparkPopover.Content>
    </SparkPopover.Portal>
  </SparkPopover.Root>;
}

export function Toolbar({ children }: { children: ReactNode }) {
  return <div className="toolbar">{children}</div>;
}

export function AddButton({
  children,
  onClick,
}: {
  children: ReactNode;
  onClick: () => void;
}) {
  return (
    <Button icon={<Plus size={16} />} variant="primary" onClick={onClick}>
      {children}
    </Button>
  );
}

export function TokenSwatch({ token }: { token: string }) {
  return (
    <div className="swatch">
      <span style={{ background: `var(${token})` } as CSSProperties} />
      <code>{token}</code>
    </div>
  );
}
