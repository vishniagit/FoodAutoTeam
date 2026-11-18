import { BookOpen, ChevronDown, ChevronUp, Sparkles } from "lucide-react";
import { Button } from "../../ui/primitives";
import { useRegistryTableState } from "../../ui/table-preferences";
import { u22 } from "../../i18n/u22";

/** U22: what an AI table is, typical uses on SlimTeam data and how to start. Collapsed state is a user preference. */
export default function TablesIntro({ go }: { go: (path: string) => void }) {
  const pref = useRegistryTableState("tables.intro");
  // On a phone the explainer is long: collapsed until the user opens it.
  const hidden =
    pref.state.introHidden ??
    (typeof window !== "undefined" && window.matchMedia?.("(max-width: 600px)").matches === true);
  const c = u22.tables;
  if (hidden)
    return (
      <div className="u22-intro-collapsed">
        <Button
          variant="ghost"
          size="compact"
          icon={<Sparkles size={16} />}
          aria-expanded={false}
          onClick={() => pref.save({ introHidden: false })}
        >
          {c.show}
          <ChevronDown size={16} aria-hidden="true" />
        </Button>
      </div>
    );
  return (
    <section className="u22-intro" aria-labelledby="u22-tables-intro">
      <div className="u22-intro-head">
        <h2 id="u22-tables-intro">
          <Sparkles size={18} aria-hidden="true" /> {c.introTitle}
        </h2>
        <Button
          variant="ghost"
          size="compact"
          aria-expanded
          onClick={() => pref.save({ introHidden: true })}
        >
          {c.hide}
          <ChevronUp size={16} aria-hidden="true" />
        </Button>
      </div>
      <p className="u22-intro-lead">{c.introLead}</p>
      <div className="u22-intro-grid">
        <div>
          <h3>{c.usesTitle}</h3>
          <ul className="u22-uses">
            {c.uses.map(([title, example]) => (
              <li key={title}>
                <strong>{title}</strong>
                <span className="muted">{example}</span>
              </li>
            ))}
          </ul>
        </div>
        <div>
          <h3>{c.stepsTitle}</h3>
          <ol className="u22-steps">
            {c.steps.map(([title, text]) => (
              <li key={title}>
                <strong>{title}</strong>
                <span className="muted">{text}</span>
              </li>
            ))}
          </ol>
        </div>
      </div>
      <a
        className="u22-intro-link"
        href="/help?section=tables"
        onClick={(e) => {
          e.preventDefault();
          go("/help?section=tables");
        }}
      >
        <BookOpen size={16} aria-hidden="true" /> {c.helpLink}
      </a>
    </section>
  );
}
