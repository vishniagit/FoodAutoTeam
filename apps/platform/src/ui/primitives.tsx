// Keep the shared styles in their original cascade order.
import "../explain/ExplainValue";
import "./ai-progress.css";
import "./BlockMenu";
import { forwardRef, type ButtonHTMLAttributes, type ReactNode } from "react";
import { Slot } from "@radix-ui/react-slot";
import { cva, type VariantProps } from "class-variance-authority";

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

export { Field, FormSection, Input, Textarea, FileInput, type Option, Select, Checkbox, Switch } from "./form-fields";
export { NavIcon } from "./NavIcon";
export { Tooltip, Badge, marketplaceLabel, MarketplaceTag, Money, Delta, Avatar, ProductThumb } from "./indicators";
export { CardTitleScope, Card, ButtonGroup, RowActions, Segmented } from "./cards";
export { Sparkline, Kpi } from "./metrics";
export { EmptyState, Skeleton, JobProgress, PeriodPicker, DatePicker, Separator, Metric, FilterChip, PageHeader, Toolbar, AddButton, TokenSwatch } from "./layout-controls";

export { AccentOptions, accentPaletteTitle } from "./AccentOptions";
export { OverviewStrip } from "./OverviewStrip";
