import "./parameter-link.css";
import { useExperience } from "../../experience/context";
import { calculations as t } from "./calculation-copy";

export function ParameterLink({ parameter, label, text }: { parameter: string; label: string; text?: string }) {
  const me = useExperience()?.me;
  if (!(me?.effective_roles ?? me?.roles ?? []).some(role => role === "head" || role === "admin")) return null;
  return <a className="parameter-link" href={`/settings?tab=calculations&parameter=${encodeURIComponent(parameter)}`}
    aria-label={t.configure(label)} title={t.configure(label)}>{text ?? "⚙"}</a>;
}
