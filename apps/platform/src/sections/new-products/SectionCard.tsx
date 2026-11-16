import type { ComponentProps } from "react";
import { Card } from "../../ui/primitives";
/** Section content uses the UI kit card with its normal content inset. */
export function SectionCard({
  children,
  ...props
}: ComponentProps<typeof Card>) {
  return (
    <Card {...props}>
      <div className="stack n11-card-body">{children}</div>
    </Card>
  );
}
