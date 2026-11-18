import { ArrowRight, BookOpen, Sparkles } from "lucide-react";
import { t24 } from "../../i18n/t24";

/** T24: two lines on what an AI table is plus «Подробнее»; with no tables yet — three steps by example. */
export default function TablesIntro({ go, empty = false }: { go: (path: string) => void; empty?: boolean }) {
  const more = (
    <a
      className="t24-more"
      href="/help?section=tables"
      onClick={(e) => {
        e.preventDefault();
        go("/help?section=tables");
      }}
    >
      <BookOpen size={16} aria-hidden="true" /> {t24.intro.more}
    </a>
  );
  if (!empty)
    return (
      <section className="t24-intro" aria-label={t24.intro.line1} data-testid="tables-intro">
        <Sparkles size={18} aria-hidden="true" />
        <p>
          {t24.intro.line1}
          <br />
          <span className="muted">{t24.intro.line2}</span> {more}
        </p>
      </section>
    );
  return (
    <section className="t24-empty" aria-labelledby="t24-empty-title" data-testid="tables-intro">
      <h2 id="t24-empty-title">
        <Sparkles size={18} aria-hidden="true" /> {t24.empty.title}
      </h2>
      <p className="t24-empty-lead">
        {t24.empty.lead} {more}
      </p>
      <ol className="t24-how" aria-label={t24.empty.stepsLabel}>
        {t24.empty.steps.map((step, index) => (
          <li key={step.title} className={`t24-how-step t24-how-${index + 1}`}>
            <span className="t24-how-number" aria-hidden="true">
              {index + 1}
            </span>
            <strong>{step.title}</strong>
            <span className="muted small">{step.text}</span>
            <span className="t24-how-sample">{step.sample}</span>
            {index < 2 && <ArrowRight className="t24-how-arrow" size={18} aria-hidden="true" />}
          </li>
        ))}
      </ol>
    </section>
  );
}
