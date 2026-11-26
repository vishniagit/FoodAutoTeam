import { Info } from "lucide-react";
import { p23 } from "../i18n/p23";
import { Popover } from "../ui/overlays";
import { IconButton } from "../ui/primitives";
import "./field-help.css";

export function FieldHelp({
  title,
  text,
  example,
}: {
  title: string;
  text: string;
  example?: string;
}) {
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
