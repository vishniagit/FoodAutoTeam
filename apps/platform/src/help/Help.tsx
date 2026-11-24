import { useScreenParams } from "../experience/Navigation";
import { useEffect, useMemo, useRef, useState } from "react";
import { CircleHelp, Info } from "lucide-react";
import { toast } from "sonner";
import {
  Button,
  Card,
  IconButton,
  Input,
  Select,
  Tooltip,
} from "../ui/primitives";
import { SidePanel } from "../ui/SidePanel";
import { Dialog } from "../ui/overlays";
import { p23 as t } from "../i18n/p23";
import { useExperience } from "../experience/context";
import {
  guides,
  permittedGuides,
  searchGuides,
  shellSteps,
  whatsNew,
  type HelpStep,
} from "./content";
import type { Article } from "./tables-article";
export function FieldHelp({
  title,
  text,
  example,
}: {
  title: string;
  text: string;
  example?: string;
}) {
  return (
    <Tooltip text={`${text}${example ? ` ${example}` : ""}`}>
      <IconButton label={`${t.help}: ${title}`}>
        <Info size={14} />
      </IconButton>
    </Tooltip>
  );
}
export function helpCommands(
  sections: string[],
  permissions: string[],
  go: (path: string) => void,
) {
  return [
    { id: "help", label: t.help, action: () => go("/help") },
    ...permittedGuides(sections, permissions).map((g) => ({
      id: `help-${g.id}`,
      label: `${t.help}: ${g.title}`,
      action: () => go(`/help?section=${g.id}`),
    })),
  ];
}
export function HelpCenter() {
  const context = useExperience();
  const [query, setQuery] = useState(""),
    [role, setRole] = useState("all");
  const section = useScreenParams().get("section");
  if (!context) return null;
  const available = permittedGuides(
    context.me.sections,
    context.me.permissions,
  );
  const results = searchGuides(
    available.filter((g) => !section || section === g.id),
    query,
    role,
  );
  return (
    <div className="p23-help">
      <div className="p23-inline-actions">
        <Input
          label={t.searchHelp}
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
        <Select
          label={t.roles}
          value={role}
          onChange={setRole}
          options={[
            { value: "all", label: t.allRoles },
            ...(["head", "marketplace_manager", "designer"] as const).map(
              (value) => ({ value, label: t[value] }),
            ),
          ]}
        />
        {section && (
          <Button onClick={() => context.go("/help")}>{t.help}</Button>
        )}
      </div>
      {results.map((g) => (
        <Card title={g.title} key={g.id}>
          {g.article && (
            <ArticleView article={g.article} open={section === g.id} />
          )}
          <Steps steps={g.steps} />
        </Card>
      ))}
      {!results.length && <p role="status">{t.noHelp}</p>}
      <Card title={t.news}>
        <ul>
          {whatsNew.map((item) => (
            <li key={item}>{item}</li>
          ))}
        </ul>
      </Card>
    </div>
  );
}
function ArticleView({ article, open }: { article: Article; open: boolean }) {
  return (
    <details
      className="p23-help-article"
      open={open}
      data-testid="help-article"
    >
      <summary>{article.title}</summary>
      <p>{article.lead}</p>
      {article.sections.map((section) => (
        <section key={section.heading}>
          <h3>{section.heading}</h3>
          {section.paragraphs?.map((text) => (
            <p key={text}>{text}</p>
          ))}
          {section.table && (
            <div className="p23-help-table" role="region" aria-label={section.heading} tabIndex={0}>
              <table>
                <thead>
                  <tr>
                    {section.table.head.map((cell) => (
                      <th key={cell} scope="col">
                        {cell}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {section.table.rows.map((row) => (
                    <tr key={row[0]}>
                      {row.map((cell, i) => (
                        <td key={i}>{cell}</td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {section.items && (
            <ul>
              {section.items.map((text) => (
                <li key={text}>{text}</li>
              ))}
            </ul>
          )}
        </section>
      ))}
    </details>
  );
}
function Steps({
  steps,
  show,
}: {
  steps: HelpStep[];
  show?: (step: HelpStep) => void;
}) {
  const context = useExperience();
  return (
    <ol className="p23-help-steps">
      {steps.map((s, i) => (
        <li key={i}>
          <strong>{s.title}</strong>
          <p>{s.text}</p>
          <Button onClick={() => (show ? show(s) : context?.go(s.path))}>
            {t.showOnScreen}
          </Button>
        </li>
      ))}
    </ol>
  );
}
export function SectionHelp({ section }: { section: string }) {
  const context = useExperience();
  const [open, setOpen] = useState(false),
    [tour, setTour] = useState<string | null>(null),
    [index, setIndex] = useState(0);
  const highlighted = useRef<HTMLElement | null>(null);
  const timers = useRef(new Set<number>());
  const suppress = useRef(new Set<string>());
  const guide = guides.find((g) => g.id === section);
  const steps =
    tour === "shell"
      ? shellSteps
      : (guides.find((g) => g.id === tour)?.steps ?? []);
  const progress = useMemo(
    () => context?.me.prefs.help_progress ?? {},
    [context?.me.prefs.help_progress],
  );
  useEffect(() => {
    if (!context || !guide || tour || open || suppress.current.has(section))
      return;
    const key = !progress["shell-v1"]
      ? "shell"
      : !progress[`${section}-v${guide.version ?? 1}`]
        ? section
        : null;
    if (!key) return;
    const timer = setTimeout(() => {
      if (!document.querySelector('[role="dialog"]')) {
        setTour(key);
        setIndex(0);
      }
    }, 600);
    return () => clearTimeout(timer);
  }, [context, guide, section, progress, tour, open]);
  useEffect(() => {
    const scheduled = timers.current;
    return () => {
      highlighted.current?.classList.remove("p23-highlight");
      scheduled.forEach((id) => {
        window.clearInterval(id);
        window.clearTimeout(id);
      });
    };
  }, []);
  const show = (step: HelpStep) => {
    setOpen(false);
    context?.go(step.path);
    highlighted.current?.classList.remove("p23-highlight");
    let attempts = 0;
    const timer = window.setInterval(() => {
      const el = [
        ...document.querySelectorAll<HTMLElement>(step.selector),
      ].find((el) => !el.closest("[hidden]") && el.getClientRects().length);
      if (el || ++attempts > 30) {
        window.clearInterval(timer);
        timers.current.delete(timer);
        if (el) {
          highlighted.current = el;
          el.classList.add("p23-highlight");
          el.scrollIntoView({ block: "center", behavior: "instant" });
          const fade = window.setTimeout(() => {
            el.classList.remove("p23-highlight");
            timers.current.delete(fade);
          }, 5000);
          timers.current.add(fade);
        }
      }
    }, 100);
    timers.current.add(timer);
  };
  const finish = (state: "done" | "skipped") => {
    if (tour) {
      suppress.current.add(section);
      context?.update({
        help_progress: {
          ...progress,
          [`${tour}-v${guides.find((g) => g.id === tour)?.version ?? 1}`]:
            state,
        },
      });
    }
    setTour(null);
    setIndex(0);
  };
  if (!context || !guide) return null;
  return (
    <>
      <div className="p23-help-trigger">
        <IconButton
          label={`${t.sectionHelp}: ${guide.title}`}
          onClick={() => setOpen(true)}
        >
          <CircleHelp size={18} />
        </IconButton>
      </div>
      <SidePanel
        open={open}
        close={() => setOpen(false)}
        title={t.how}
        description={guide.title}
        className="p23-help-panel"
      >
        <Steps steps={guide.steps} show={show} />
        <div className="stack">
          <Button
            onClick={() => {
              setOpen(false);
              setTour(section);
              setIndex(0);
            }}
          >
            {t.tour}
          </Button>
          <Button
            onClick={() => {
              setOpen(false);
              setTour("shell");
              setIndex(0);
            }}
          >
            {t.shellTour}
          </Button>
          <Button
            onClick={() => {
              setOpen(false);
              context.go("/help");
            }}
          >
            {t.help}
          </Button>
        </div>
      </SidePanel>
      <Dialog
        open={!!tour}
        onOpenChange={(value) => {
          if (!value) finish("skipped");
        }}
        title={
          tour === "shell"
            ? t.shellTour
            : `${t.tour}: ${guides.find((g) => g.id === tour)?.title ?? ""}`
        }
        description={t.tourStep(index + 1, steps.length)}
      >
        {steps[index] && (
          <div className="p23-tour" key={`${tour}:${index}`}>
            <h3>{steps[index].title}</h3>
            <p>{steps[index].text}</p>
            <Button
              onClick={() => {
                show(steps[index]);
                toast.info(steps[index].title);
              }}
            >
              {t.showOnScreen}
            </Button>
            <div className="p23-tour-progress">
              <Button onClick={() => finish("skipped")}>{t.skip}</Button>
              <Button
                disabled={index === 0}
                onClick={() => setIndex(index - 1)}
              >
                {t.previous}
              </Button>
              <Button
                variant="primary"
                onClick={() =>
                  index === steps.length - 1
                    ? finish("done")
                    : setIndex(index + 1)
                }
              >
                {index === steps.length - 1 ? t.done : t.next}
              </Button>
            </div>
          </div>
        )}
      </Dialog>
    </>
  );
}
