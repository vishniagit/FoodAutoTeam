import { Info } from "lucide-react";
import { p23 } from "../i18n/p23";
import { Popover } from "../ui/overlays";
import { IconButton, Tooltip } from "../ui/primitives";
import type { ReactNode } from "react";
import "./field-help.css";

export function FieldHelp({
  title,
  text,
  example,
  inline,
}: {
  title: string;
  text: string;
  example?: string;
  inline?: ReactNode;
}) {
  if (inline !== undefined) return <Tooltip text={text} tapLabel={inline} />;
  const label = `${p23.help}: ${title}`;
  return (
    <Popover
      title={label}
      contentClassName="field-help-popover"
      trigger={
        <IconButton type="button" label={label}>
          <Info size={14} aria-hidden="true" />
        </IconButton>
      }
    >
      <p>
        {text}
        {example ? ` ${example}` : ""}
      </p>
    </Popover>
  );
}
