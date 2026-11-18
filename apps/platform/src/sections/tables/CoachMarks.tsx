import { useEffect, useState } from "react";
import { Button } from "../../ui/primitives";
import { useRegistryTableState } from "../../ui/table-preferences";
import { t24 } from "../../i18n/t24";

const TARGETS = ["data", "rule", "sample"] as const;

/**
 * T24: first open of a template table — three steps that point at the real controls
 * (data → the AI column's rule → «Проба на 5 строках»). Shown once per user; «Пропустить» also ends it.
 */
export default function CoachMarks({ root }: { root: HTMLElement | null }) {
  const pref = useRegistryTableState("tables.coach");
  const [step, setStep] = useState(0);
  const done = !!pref.state.coachDone;
  useEffect(() => {
    if (done || !root) return;
    const target = root.querySelector<HTMLElement>(`[data-coach="${TARGETS[step]}"]`);
    if (!target) return;
    target.setAttribute("data-coach-active", "");
    target.scrollIntoView?.({ block: "nearest", behavior: "smooth" });
    return () => target.removeAttribute("data-coach-active");
  }, [done, root, step]);
  if (done) return null;
  const finish = () => pref.save({ coachDone: true });
  const current = t24.coach.steps[step];
  return (
    <section className="t24-coach" role="region" aria-label={t24.coach.label} aria-live="polite" data-testid="coach-marks">
      <p className="t24-coach-step small muted">{t24.coach.step(step + 1, TARGETS.length)}</p>
      <h2>{current.title}</h2>
      <p>{current.text}</p>
      <div className="t24-coach-actions">
        {step > 0 && (
          <Button size="compact" onClick={() => setStep(step - 1)}>
            {t24.coach.back}
          </Button>
        )}
        {step < TARGETS.length - 1 ? (
          <Button size="compact" variant="primary" onClick={() => setStep(step + 1)}>
            {t24.coach.next}
          </Button>
        ) : (
          <Button size="compact" variant="primary" onClick={finish}>
            {t24.coach.done}
          </Button>
        )}
        {step < TARGETS.length - 1 && (
          <Button size="compact" variant="ghost" onClick={finish}>
            {t24.coach.skip}
          </Button>
        )}
      </div>
    </section>
  );
}
