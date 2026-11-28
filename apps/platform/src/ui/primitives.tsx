import { ExplainValue } from "../explain/ExplainValue";
import type { ExplainRequest } from "../explain/model";
import "./ai-progress.css";
import { BlockMenuHint } from "./BlockMenuHint";
import { BlockMenu, type BlockMenuProps } from "./BlockMenu";
import { NavIcon } from "./NavIcon";
import { c } from "../i18n/real";
import { data, photoUrl } from "../lab/model";
import { msg, fmt } from "../i18n/ru";
import {
  cloneElement,
  createContext,
  forwardRef,
  lazy,
  Suspense,
  useId,
  useLayoutEffect,
  useRef,
  useState,
  type ReactElement,
  type HTMLAttributes,
  type TextareaHTMLAttributes,
  type ButtonHTMLAttributes,
  type InputHTMLAttributes,
  type ReactNode,
  type CSSProperties,
} from "react";
import * as Check from "@radix-ui/react-checkbox";
import * as Toggle from "@radix-ui/react-switch";
import * as Dropdown from "@radix-ui/react-select";
import { Slot } from "@radix-ui/react-slot";
import { cva, type VariantProps } from "class-variance-authority";
import { AnimatedNumber, KpiNumberScope } from "./AnimatedNumber";
import * as SparkPopover from "@radix-ui/react-popover";
import * as Tips from "@radix-ui/react-tooltip";
import {
  Check as CheckIcon,
  ChevronDown,
  ArrowUpRight,
  ArrowDownRight,
  Package,
  Plus,
  CircleCheck,
  TriangleAlert,
  OctagonAlert,
  Info,
} from "lucide-react";
import { layoutCopy as l1 } from "../i18n/layout";
import { AttentionIcon, AttentionMark, attentionProps, type AttentionLevel } from "./Attention";
import { delta } from "../lib/format";
import { useMoneyFormat } from "../sections/settings/display-model";
import { usePhoneLayout } from "./usePhoneLayout";

export type Tone =
  "neutral" | "success" | "warning" | "serious" | "danger" | "info";
export const buttonVariants = cva("button", {
  variants: {
    variant: {
      primary: "primary",
      secondary: "secondary",
      ghost: "ghost",
      danger: "danger",
    },
    size: {
      default: "size-default",
      compact: "size-compact",
      large: "size-large",
      icon: "size-icon",
    },
  },
  defaultVariants: { variant: "secondary", size: "default" },
});
export const badgeVariants = cva("badge", {
  variants: {
    tone: {
      neutral: "neutral",
      success: "success",
      warning: "warning",
      serious: "serious",
      danger: "danger",
      info: "info",
    },
  },
  defaultVariants: { tone: "neutral" },
});
export const Button = forwardRef<
  HTMLButtonElement,
  ButtonHTMLAttributes<HTMLButtonElement> &
    VariantProps<typeof buttonVariants> & {
      icon?: ReactNode;
      asChild?: boolean;
      /** U22: an AI or long action is starting — spinner, disabled, aria-busy. */
      busy?: boolean;
    }
>(function Button(
  {
    variant = "secondary",
    size,
    icon,
    asChild = false,
    busy = false,
    children,
    className = "",
    ...props
  },
  ref,
) {
  const Component = asChild ? Slot : "button";
  return (
    <Component
      ref={ref}
      className={buttonVariants({ variant, size, className })}
      {...props}
      {...(busy ? { disabled: true, "aria-busy": true, "data-busy": "" } : {})}
    >
      {asChild ? (
        children
      ) : (
        <>
          {busy ? <span className="ai-spinner" aria-hidden="true" /> : icon}
          {children}
        </>
      )}
    </Component>
  );
});
export function IconButton({
  label,
  children,
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { label: string }) {
  return (
    <Button
      variant="ghost"
      size="icon"
      aria-label={label}
      title={label}
      {...props}
    >
      {children}
    </Button>
  );
}
export function Field({
  label,
  hint,
  labelAside,
  error,
  id: suppliedId,
  children,
  className = "",
}: {
  label: string;
  hint?: string;
  labelAside?: ReactNode;
  error?: string;
  id?: string;
  children: ReactElement<HTMLAttributes<HTMLElement>>;
  className?: string;
}) {
  const generated = useId();
  const id = suppliedId ?? generated;
  const describedBy =
    [
      children.props["aria-describedby"],
      hint && `${id}-hint`,
      error && `${id}-error`,
    ]
      .filter(Boolean)
      .join(" ") || undefined;
  const name = <label id={`${id}-label`} htmlFor={id} title={label}>{label}</label>;
  return (
    <div className={`field ${className}`}>
      {labelAside ? <div className="field-label-with-help">{name}{labelAside}</div> : name}
      {cloneElement(children, {
        id,
        "aria-labelledby":
          children.props["aria-labelledby"] ??
          (children.props["aria-label"] ? undefined : `${id}-label`),
        "aria-describedby": describedBy,
        "aria-invalid": error ? true : children.props["aria-invalid"],
      })}
      {hint && <small id={`${id}-hint`}>{hint}</small>}
      {error && (
        <small className="field-error" id={`${id}-error`} role="alert">
          {error}
        </small>
      )}
    </div>
  );
}
export function FormSection({
  title,
  description,
  children,
  className = "",
}: {
  title?: string;
  description?: string;
  children: ReactNode;
  className?: string;
}) {
  return (
    <fieldset className={`form-section ${className}`}>
      {title && <legend>{title}</legend>}
      {description && <p className="muted">{description}</p>}
      <div className="form-section-grid">{children}</div>
    </fieldset>
  );
}
export function Input({
  label,
  hint,
  labelAside,
  error,
  placeholder,
  ...props
}: InputHTMLAttributes<HTMLInputElement> & {
  label: string;
  hint?: string;
  labelAside?: ReactNode;
  error?: string;
}) {
  if (props.type === "file")
    return <FileInput label={label} hint={hint} error={error} {...props} />;
  const fallback = !placeholder?.trim() &&
    (!props.type || ["text", "search", "tel", "url", "email", "password", "number"].includes(props.type));
  return (
    <Field label={label} labelAside={labelAside} hint={hint} error={error} id={props.id}>
      <input {...props} placeholder={fallback ? label : placeholder}
        data-fallback-placeholder={fallback || undefined} />
    </Field>
  );
}
export function Textarea({
  label,
  hint,
  error,
  placeholder,
  ...props
}: TextareaHTMLAttributes<HTMLTextAreaElement> & {
  label: string;
  hint?: string;
  error?: string;
}) {
  return (
    <Field label={label} hint={hint} error={error} id={props.id}>
      <textarea rows={4} {...props} placeholder={placeholder?.trim() ? placeholder : label}
        data-fallback-placeholder={!placeholder?.trim() || undefined} />
    </Field>
  );
}
export function FileInput({
  label,
  hint,
  error,
  onChange,
  onFileChange,
  ...props
}: Omit<InputHTMLAttributes<HTMLInputElement>, "value" | "defaultValue"> & {
  label: string;
  hint?: string;
  error?: string;
  onFileChange?: (file: File | null) => void;
}) {
  const generatedId = useId();
  const id = props.id ?? generatedId;
  const input = useRef<HTMLInputElement>(null);
  const [files, setFiles] = useState<File[]>([]);
  const [dragging, setDragging] = useState(false);
  const change = (list: FileList | null) => {
    const next = Array.from(list ?? []);
    setFiles(next);
    onFileChange?.(next[0] ?? null);
  };
  const choose = () => input.current?.click();
  const clear = () => {
    if (!input.current) return;
    input.current.value = "";
    input.current.dispatchEvent(new Event("change", { bubbles: true }));
  };
  return (
    <div className={`field file-field ${dragging ? "file-dragging" : ""}`}>
      <label id={`${id}-label`} htmlFor={id}>
        {label}
      </label>
      <input
        {...props}
        id={id}
        ref={input}
        type="file"
        className="sr-only file-native"
        tabIndex={-1}
        aria-describedby={hint || error ? `${id}-hint` : undefined}
        onChange={(event) => {
          change(event.target.files);
          onChange?.(event);
        }}
      />
      <div
        className="file-drop"
        onDragOver={(event) => {
          if (!props.disabled) {
            event.preventDefault();
            setDragging(true);
          }
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(event) => {
          event.preventDefault();
          event.stopPropagation();
          setDragging(false);
          if (props.disabled || !input.current) return;
          const transfer = new DataTransfer();
          Array.from(event.dataTransfer.files)
            .slice(0, props.multiple ? undefined : 1)
            .forEach((file) => transfer.items.add(file));
          input.current.files = transfer.files;
          input.current.dispatchEvent(new Event("change", { bubbles: true }));
        }}
      >
        <Button type="button" disabled={props.disabled} onClick={choose}>
          {l1.chooseFile}
        </Button>
        <span className="file-summary" role="status">
          {files.length
            ? files
                .map((file) => `${file.name} · ${l1.fileSize(file.size)}`)
                .join(", ")
            : l1.dropFile}
        </span>
        {!!files.length && (
          <Button
            type="button"
            variant="ghost"
            disabled={props.disabled}
            onClick={clear}
          >
            {l1.removeFile}
          </Button>
        )}
      </div>
      {(hint || error) && (
        <small
          id={`${id}-hint`}
          className={error ? "field-error" : undefined}
          role={error ? "alert" : undefined}
        >
          {error || hint}
        </small>
      )}
    </div>
  );
}
export type Option = { value: string; label: string };
export function Select({
  label,
  accessibleLabel,
  value,
  onChange,
  options,
  hint,
  labelAside,
  error,
  required,
  disabled,
}: {
  hint?: string;
  labelAside?: ReactNode;
  error?: string;
  required?: boolean;
  disabled?: boolean;
  label: string;
  accessibleLabel?: string;
  value: string;
  onChange: (value: string) => void;
  options: readonly Option[];
}) {
  return (
    <Dropdown.Root
      value={value}
      onValueChange={onChange}
      required={required}
      disabled={disabled}
    >
      <Field label={label} labelAside={labelAside} hint={hint} error={error} className="select-field">
        <Dropdown.Trigger
          className="select"
          aria-label={accessibleLabel ?? label}
          title={options.find((o) => o.value === value)?.label}
        >
          <Dropdown.Value data-select-value="" />
          <Dropdown.Icon>
            <ChevronDown size={14} />
          </Dropdown.Icon>
        </Dropdown.Trigger>
      </Field>
      <Dropdown.Portal>
        <Dropdown.Content
          className="select-content"
          position="popper"
          sideOffset={5}
        >
          <Dropdown.Viewport>
            {options.map((o) => (
              <Dropdown.Item
                className="select-item"
                key={o.value}
                value={o.value}
              >
                <Dropdown.ItemText>{o.label}</Dropdown.ItemText>
                <Dropdown.ItemIndicator>
                  <CheckIcon size={14} />
                </Dropdown.ItemIndicator>
              </Dropdown.Item>
            ))}
          </Dropdown.Viewport>
        </Dropdown.Content>
      </Dropdown.Portal>
    </Dropdown.Root>
  );
}
export function Checkbox({
  label,
  checked,
  onChange,
  showLabel = false,
  disabled = false,
}: {
  label: string;
  checked: boolean;
  onChange: (checked: boolean) => void;
  showLabel?: boolean;
  disabled?: boolean;
}) {
  const control = (
    <Check.Root
      className="checkbox"
      aria-label={label}
      checked={checked}
      disabled={disabled}
      onCheckedChange={(v) => onChange(v === true)}
    >
      <Check.Indicator>
        <CheckIcon size={14} />
      </Check.Indicator>
    </Check.Root>
  );
  return showLabel ? (
    <label className="checkbox-label">
      {control}
      <span>{label}</span>
    </label>
  ) : (
    control
  );
}
export function Switch({
  label,
  checked,
  onChange,
  disabled,
}: {
  label: string;
  checked: boolean;
  onChange: (checked: boolean) => void;
  disabled?: boolean;
}) {
  return (
    <label className="switch-label">
      <Toggle.Root
        className="switch"
        aria-label={label}
        checked={checked}
        onCheckedChange={onChange}
        disabled={disabled}
      >
        <Toggle.Thumb className="switch-thumb" />
      </Toggle.Root>
      {label}
    </label>
  );
}
export function Tooltip({
  text,
  children,
}: {
  text: string;
  children: ReactNode;
}) {
  return (
    <Tips.Provider delayDuration={150}>
      <Tips.Root>
        <Tips.Trigger asChild>{children}</Tips.Trigger>
        <Tips.Portal>
          <Tips.Content className="tooltip" sideOffset={8}>
            {text}
            <Tips.Arrow />
          </Tips.Content>
        </Tips.Portal>
      </Tips.Root>
    </Tips.Provider>
  );
}
export function Badge({
  children,
  tone = "neutral",
}: {
  children: ReactNode;
  tone?: Tone;
}) {
  const StatusIcon = {
    neutral: null,
    success: CircleCheck,
    warning: TriangleAlert,
    serious: TriangleAlert,
    danger: OctagonAlert,
    info: Info,
  }[tone];
  return (
    <span className={badgeVariants({ tone })}>
      {StatusIcon && <StatusIcon size={12} aria-hidden="true" />}
      {children}
    </span>
  );
}
export function MarketplaceTag({ market }: { market: string }) {
  return (
    <span className={`market ${market}`}>
      <span className="market-key" aria-hidden="true" />
      {{ wb: "WB", ozon: "Ozon", ym: msg("yam") }[market] ?? market}
    </span>
  );
}
export function Money({
  value,
  reason,
}: {
  value: number | null;
  reason?: string;
}) {
  const money = useMoneyFormat();
  return (
    <span
      className={value === null ? "muted" : "money"}
      title={value === null ? reason : undefined}
    >
      {value === null ? (
        money(null)
      ) : (
        <AnimatedNumber value={value} format={money} />
      )}
      {value === null && reason && <small className="reason">{reason}</small>}
    </span>
  );
}
export function Delta({
  value,
  inverse = false,
}: {
  value: number | null;
  /** H18: growth is bad (returns, return rate): the colour flips, the arrow does not. */
  inverse?: boolean;
}) {
  return (
    <span
      title={value === null ? c.noBaseline : undefined}
      key={value ?? "missing"}
      className={`delta ${value === null ? "muted" : inverse ? (value > 0 ? "negative" : "positive") : value >= 0 ? "positive" : "negative"}`}
    >
      {value !== null &&
        (value >= 0 ? (
          <ArrowUpRight size={14} />
        ) : (
          <ArrowDownRight size={14} />
        ))}
      {value === null ? "—" : delta(value)}
    </span>
  );
}
export function Avatar({
  name,
  initials,
}: {
  name: string;
  initials?: string;
}) {
  return (
    <span className="avatar" title={name} aria-label={name}>
      {initials ?? name.slice(0, 2)}
    </span>
  );
}
export function ProductThumb({
  name,
  index = 0,
  large = false,
  transitionId,
  transitionActive = false,
  photo,
}: {
  name: string;
  index?: number;
  large?: boolean;
  transitionId?: string;
  transitionActive?: boolean;
  photo?: string | null;
}) {
  const src = photoUrl(
    photo ?? data.products.find((p) => p.name === name)?.photo,
  );
  return (
    <span
      role="img"
      aria-label={src ? name : c.noPhoto}
      className={`product-thumb art-${index % 3} ${large ? "large" : ""}`}
      data-product-transition={transitionId}
      style={
        transitionId && transitionActive
          ? { viewTransitionName: `product-${transitionId}` }
          : undefined
      }
    >
      {src ? (
        <img
          src={src}
          alt=""
          aria-hidden="true"
          loading="lazy"
          decoding="async"
        />
      ) : (
        <span className="photo-placeholder" title={c.noPhoto}>
          <Package size={large ? 40 : 16} />
          {large && <small>{c.noPhoto}</small>}
        </span>
      )}
    </span>
  );
}
/** Title of the nearest card; a chart with the same title does not repeat it (rule §1). */
export const CardTitleScope = createContext<string | undefined>(undefined);
/**
 * H17 block frame: one header row (title · subtitle left, ≤2 actions and «⋯»
 * right), the body, and a footer pinned to the bottom of the card.
 */
export function Card({
  title,
  subtitle,
  aside,
  footer,
  children,
  className = "",
  blockMenu,
  attention,
}: {
  blockMenu?: Omit<BlockMenuProps, "children">;
  /** V25: the block needs action (status stripe); pair it with an `AttentionMark`. */
  attention?: AttentionLevel;
  title?: ReactNode;
  subtitle?: ReactNode;
  aside?: ReactNode;
  footer?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  const text = typeof title === "string" ? title : undefined;
  const heading = useRef<HTMLDivElement>(null);
  const overflow = useHeaderOverflow(heading, !!aside);
  return (
    <BlockMenu title={text} {...blockMenu}><section className={`card ${className}`} {...attentionProps(attention)}>
      {title && (
        <div className="card-heading" ref={heading}>
          <div className="card-heading-text">
            <BlockMenuHint title={text}><h2 title={text}>{title}</h2></BlockMenuHint>
            {subtitle && (
              <span
                className="card-subtitle"
                title={typeof subtitle === "string" ? subtitle : undefined}
              >
                {subtitle}
              </span>
            )}
          </div>
          {aside && overflow !== "body" && (
            <div className="card-actions" data-overflow={overflow === "menu" || undefined}>
              {aside}
            </div>
          )}
        </div>
      )}
      <CardTitleScope.Provider value={text}>
        {/* F21: without a «⋯» menu, actions that would cut the title open the body as its toolbar. */}
        {aside && overflow === "body" && (
          <div className="card-actions card-actions-body">{aside}</div>
        )}
        {children}
      </CardTitleScope.Provider>
      {footer && <div className="card-footer">{footer}</div>}
    </section></BlockMenu>
  );
}
/**
 * Rule §1: header actions never wrap under the title. When the title would be
 * cut, the actions move into the block «⋯» menu (BlockMenu reads them from
 * `[data-overflow]`), and come back once the header is wide enough again.
 * F21: a card without a «⋯» menu shows them as the first row of its body.
 */
function useHeaderOverflow(
  heading: { current: HTMLDivElement | null },
  enabled: boolean,
) {
  const [overflow, setOverflow] = useState<false | "menu" | "body">(false);
  const width = useRef(0);
  useLayoutEffect(() => {
    const element = heading.current;
    if (!enabled || !element || typeof ResizeObserver === "undefined") return;
    const check = () => {
      const title = element.querySelector<HTMLElement>(".card-heading-text > h2");
      const current = element.clientWidth;
      if (!title || !current) return;
      const mode = element.parentElement?.querySelector(":scope > .block-menu-trigger")
        ? "menu"
        : "body";
      setOverflow((hidden) => {
        if (hidden) {
          if (current > width.current + 48) return false;
          return hidden;
        }
        const cut =
          title.scrollWidth > title.clientWidth + 1 ||
          title.scrollHeight > title.clientHeight + 1 ||
          title.clientWidth < 48;
        if (cut) width.current = current;
        return cut ? mode : false;
      });
    };
    const observer = new ResizeObserver(check);
    observer.observe(element);
    check();
    return () => observer.disconnect();
  }, [heading, enabled, overflow]);
  return overflow;
}
/** Buttons of one group: same height, 8 px apart, never glued (rule §2). */
export function ButtonGroup({
  children,
  label,
  className = "",
}: {
  children: ReactNode;
  label?: string;
  className?: string;
}) {
  return (
    <div className={`button-group ${className}`} role={label ? "group" : undefined} aria-label={label}>
      {children}
    </div>
  );
}
/** Actions of a list row: right side, small, 8 px apart; under the text on a phone. */
export function RowActions({ children }: { children: ReactNode }) {
  return <div className="row-actions">{children}</div>;
}
/**
 * One segmented control with a shared track — not two glued buttons. Toggle
 * buttons (`aria-pressed`) in one labelled group, reachable with Tab.
 */
export function Segmented<T extends string>({
  value,
  onChange,
  items,
  label,
}: {
  value: T;
  onChange: (value: T) => void;
  items: { value: T; label: string }[];
  label: string;
}) {
  return (
    <div className="segmented-control" role="group" aria-label={label}>
      {items.map((item) => (
        <button
          key={item.value}
          type="button"
          aria-pressed={item.value === value}
          className="segmented-item"
          onClick={() => onChange(item.value)}
        >
          {item.label}
        </button>
      ))}
    </div>
  );
}
const DetailedChart = lazy(() => import("./Chart"));
export function Sparkline({
  values,
  labels,
  unit = msg("chart_unit_money"),
  compact = false,
  id,
  label,
  grain,
  aggregation,
  seriesId,
}: {
  aggregation?: import("./chart-model").ChartDataset["aggregation"];
  seriesId?: string;
  grain?: "day" | "week" | "month";
  id?: string;
  label?: string;
  values: (number | null)[];
  labels?: string[];
  unit?: string;
  compact?: boolean;
}) {
  const finite = values.filter(
    (v): v is number => v !== null && Number.isFinite(v),
  );
  const max = finite.length ? Math.max(...finite) : 0,
    min = finite.length ? Math.min(...finite) : 0;
  const y = (value: number) =>
    max === min ? 18 : 32 - ((value - min) / (max - min)) * 28;
  const paths: string[] = [];
  let segment = "";
  values.forEach((v, i) => {
    if (v === null || !Number.isFinite(v)) {
      if (segment) paths.push(segment);
      segment = "";
    } else
      segment += `${segment ? " L" : "M"} ${((i * 120) / Math.max(values.length - 1, 1)).toFixed(2)} ${y(v).toFixed(2)}`;
  });
  if (segment) paths.push(segment);
  const lastIndex = values.reduce<number>(
    (last, value, index) =>
      value === null || !Number.isFinite(value) ? last : index,
    -1,
  );
  const lastX = (lastIndex * 120) / Math.max(values.length - 1, 1);
  const lastY = y(values[lastIndex] ?? 0);
  const graphic = (
    <svg
      className={`sparkline ${compact ? "sparkline-compact" : ""}`}
      style={{
        color:
          seriesId === "negative"
            ? "var(--danger)"
            : seriesId === "positive"
              ? "var(--success)"
              : seriesId && ["wb", "ozon", "ym"].includes(seriesId)
                ? `var(--mp-${seriesId})`
                : "var(--accent)",
      }}
      data-market={
        seriesId && ["wb", "ozon", "ym"].includes(seriesId)
          ? seriesId
          : undefined
      }
      viewBox="-8 -4 136 44"
      aria-hidden="true"
    >
      {values.every((v) => v !== null) &&
        paths.map((d, i) => (
          <path
            key={`fill-${i}`}
            d={`${d} L 120 36 L 0 36 Z`}
            className="sparkline-fill"
            stroke="none"
          />
        ))}
      {paths.map((d, i) => (
        <path
          key={i}
          d={d}
          fill="none"
          stroke="currentColor"
          strokeWidth="2"
          strokeDasharray={
            seriesId === "ozon" ? "8 3" : seriesId === "ym" ? "3 3" : undefined
          }
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      ))}
      {lastIndex >= 0 && (
        <g fill="currentColor" stroke="var(--surface)" strokeWidth="2">
          {seriesId === "ozon" ? (
            <rect x={lastX - 6} y={lastY - 6} width={12} height={12} />
          ) : seriesId === "ym" ? (
            <polygon
              points={`${lastX},${lastY - 7} ${lastX + 7},${lastY + 6} ${lastX - 7},${lastY + 6}`}
            />
          ) : (
            <circle cx={lastX} cy={lastY} r={6} />
          )}
        </g>
      )}
    </svg>
  );
  return (
    <SparkPopover.Root>
      <SparkPopover.Trigger asChild>
        <button
          className="sparkline-control"
          style={
            seriesId && ["wb", "ozon", "ym"].includes(seriesId)
              ? { color: `var(--mp-${seriesId})` }
              : undefined
          }
          aria-label={
            label ??
            (unit.includes(c.weekKey) || grain === "week"
              ? c.trendWeeks
              : fmt("sparkline_days", values.length))
          }
        >
          {graphic}
        </button>
      </SparkPopover.Trigger>
      <SparkPopover.Portal>
        <SparkPopover.Content
          className="popover sparkline-data"
          sideOffset={8}
          collisionPadding={8}
          aria-label={label ?? msg("chart_data")}
        >
          <Suspense fallback={<Skeleton rows={4} />}>
            <DetailedChart
              id={id}
              label={label ?? msg("chart_data")}
              aggregation={aggregation}
              series={
                seriesId
                  ? [
                      {
                        id: seriesId,
                        label: label ?? msg("chart_data"),
                        values,
                      },
                    ]
                  : undefined
              }
              values={values}
              labels={labels}
              unit={unit}
              grain={grain ?? (/нед/.test(unit) ? "week" : undefined)}
            />
          </Suspense>
        </SparkPopover.Content>
      </SparkPopover.Portal>
    </SparkPopover.Root>
  );
}
export function Kpi({
  label,
  value,
  change,
  values,
  trendLabels,
  hint,
  hintTitle,
  unit,
  aggregation,
  seriesId,
  href,
  navigate,
  evidence,
  inverse,
  attention,
  attentionIconOnly,
  note,
  explain,
}: {
  explain?: ExplainRequest;
  /** H18: a rise is bad for this measure (returns). */
  inverse?: boolean;
  /** V25: the tile needs action — value in the status colour plus an icon and a word. */
  attention?: { level: AttentionLevel; label: string; title?: string };
  attentionIconOnly?: boolean;
  /** V25: what period or object the value is for, shown in the comparison row of a tile without a comparison. */
  note?: string;
  evidence?: import("./BlockMenu-model").BlockEvidence;
  aggregation?: import("./chart-model").ChartDataset["aggregation"];
  seriesId?: string;
  href?: string;
  navigate?: (path: string) => void;
  label: string;
  value: ReactNode;
  change?: number | null;
  values?: (number | null)[];
  trendLabels?: string[];
  hint?: ReactNode;
  hintTitle?: string;
  unit?: string;
}) {
  // H17 §5: one anatomy for every tile — label, value, change + sparkline,
  // footnote. The change row is reserved even without data, so tiles line up.
  const footnote = hint ?? (change != null ? c.previous : null);
  const valueRef = useRef<HTMLElement>(null);
  useKpiFit(valueRef);
  return (
    <Card className="kpi" attention={attention?.level} blockMenu={{ title: label, kind: "kpi", href, evidence }}>
      {href && (
        <a
          className="kpi-link"
          href={href}
          aria-label={label}
          onClick={(event) => {
            if (
              navigate &&
              !event.ctrlKey &&
              !event.metaKey &&
              !event.shiftKey &&
              !event.altKey &&
              event.button === 0
            ) {
              event.preventDefault();
              navigate(href);
            }
          }}
        />
      )}
      <BlockMenuHint title={label}><span className="kpi-label" title={label}>{label}</span></BlockMenuHint>
      <strong className="kpi-value" ref={valueRef}>
        <KpiNumberScope.Provider value>
          <ExplainValue request={explain} label={label}>
          {typeof value === "number" ? (
            <AnimatedNumber
              value={value}
              format={(n) =>
                new Intl.NumberFormat("ru-RU", {
                  maximumFractionDigits: 2,
                }).format(n)
              }
            />
          ) : (
            value
          )}
          </ExplainValue>
        </KpiNumberScope.Provider>
      </strong>
      <div className="kpi-bottom kpi-trend">
        {(attention || note) && change == null && !values && !attentionIconOnly && (
          <div className="kpi-comparison">
            {attention ? (
              <AttentionMark level={attention.level} title={attention.title}>
                {note ? `${attention.label} ${note}` : attention.label}
              </AttentionMark>
            ) : (
              <span className="kpi-note">{note}</span>
            )}
          </div>
        )}
        {(change != null || values || attention && attentionIconOnly) && (
          <div className="kpi-comparison">
            {change != null ? <Delta value={change} inverse={inverse} /> : <span />}
            {/* Beside a change and a sparkline there is no room for words: the icon carries the level, the
                rule is in the tooltip and the accessible name; the tile itself already has the stripe and colour. */}
            {attention && (
              <span className="kpi-attention" role="img" aria-label={attention.label} title={attention.title ?? attention.label}>
                <AttentionIcon level={attention.level} />
              </span>
            )}
            {values && (
              <Sparkline
                aggregation={aggregation}
                seriesId={seriesId}
                values={values}
                labels={trendLabels}
                unit={unit}
                label={label}
              />
            )}
          </div>
        )}
      </div>
      <small
        className="kpi-service"
        title={hintTitle ?? (typeof hint === "string" ? hint : undefined)}
      >
        {footnote}
      </small>
    </Card>
  );
}
/**
 * F21 (V20 №15): exact amounts are never cut. When a value does not fit its
 * tile, the whole KPI row switches to one tile per line (`data-fit="single"`
 * on `.kpi-grid`) and returns once the row is wider than where it overflowed.
 */
function useKpiFit(value: { current: HTMLElement | null }) {
  useLayoutEffect(() => {
    const element = value.current;
    const grid = element?.closest<HTMLElement>(".kpi-grid");
    if (!element || !grid || typeof ResizeObserver === "undefined") return;
    const check = () => {
      const width = grid.clientWidth;
      if (!width) return;
      if (grid.dataset.fit === "single") {
        if (width > Number(grid.dataset.fitWidth || 0) + 48) {
          delete grid.dataset.fit;
          delete grid.dataset.fitWidth;
        }
        return;
      }
      if (element.scrollWidth > element.clientWidth + 1) {
        grid.dataset.fit = "single";
        grid.dataset.fitWidth = String(width);
      }
    };
    const resize = new ResizeObserver(check);
    resize.observe(grid);
    resize.observe(element);
    const text =
      typeof MutationObserver === "undefined" ? undefined : new MutationObserver(check);
    text?.observe(element, { childList: true, subtree: true, characterData: true });
    check();
    return () => {
      resize.disconnect();
      text?.disconnect();
    };
  }, [value]);
}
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
