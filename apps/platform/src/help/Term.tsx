import type { ReactNode } from "react";
import { terms, type TermId } from "../i18n/terms";
import { FieldHelp } from "./FieldHelp";

export function Term({ id, children }: { id: TermId; children?: ReactNode }) {
  const term = terms[id];
  const text = "expansion" in term && !term.help.startsWith(term.expansion)
    ? `${term.expansion}. ${term.help}`
    : term.help;
  return <FieldHelp title={term.label} text={text} inline={children ?? term.label} />;
}
