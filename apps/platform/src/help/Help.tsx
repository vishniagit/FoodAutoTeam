import { useScreenActive, useScreenAddress } from "../experience/address";
import { useEffect, useMemo, useRef, useState } from "react";
import { CircleHelp } from "lucide-react";
import { useRouter } from "@tanstack/react-router";
import { toast } from "sonner";
import { Button, Card, IconButton, Input, Select } from "../ui/primitives";
import { Dialog } from "../ui/overlays";
import { p23 as t } from "../i18n/p23";
import { useExperience } from "../experience/context";
import {
  guides,
  permittedGuides,
  searchGuides,
  helpQuery,
  shellSteps,
  type HelpStep,
} from "./content";
import {
  helpAddress, pictureGroups, pictureSize, topicText,
  type Article, type Shot, type Topic,
} from "./article";
import { activeHelpTopic, canOpenTopic, helpTopic } from "./access";
import { instructionCopy as copy } from "./copy";
import { InstructionLink, RichText } from "./RichText";
import type { Me } from "../shell/model";
import type { RefObject } from "react";
import "./articles.css";
function visibleArticleGuides(sections: readonly string[], me: Me) {
  return permittedGuides(sections, me.permissions).map((guide) => ({
    ...guide,
    article: guide.article && {
      ...guide.article,
      topics: guide.article.topics?.filter((topic) =>
        canOpenTopic(guide.id, topic, me),
      ),
    },
  }));
}

function matchingTopic(article: Article | undefined, query: string) {
  return query
    ? article?.topics?.find((topic) =>
        helpQuery(topicText(topic)).includes(query),
      )
    : undefined;
}

export function helpCommands(
  sections: string[],
  me: Me,
  go: (path: string) => void,
  query: string,
) {
  const normalized = helpQuery(query);
  const prefix = helpQuery(t.help) + ":";
  const term = normalized.startsWith(prefix)
    ? normalized.slice(prefix.length).trim()
    : normalized;
  const available = visibleArticleGuides(sections, me);
  return [
    ...(!normalized || helpQuery(t.help).includes(normalized)
      ? [{ id: "help", label: t.help, action: () => go("/help") }]
      : []),
    ...searchGuides(available, term).map((guide) => {
      const topic = helpQuery(guide.title).includes(term)
        ? undefined
        : matchingTopic(guide.article, term);
      return {
        id: `help-${guide.id}`,
        label: `${t.help}: ${guide.title}${topic && !helpQuery(guide.title).includes(term) ? ` · ${topic.title}` : ""}`,
        action: () => go(helpAddress(guide.id, topic ? topic.id : undefined)),
      };
    }),
  ];
}

export function HelpCenter() {
  const context = useExperience();
  const [query, setQuery] = useState(""),
    [role, setRole] = useState("all");
  const address = new URL(useScreenAddress(), "https://platform.invalid");
  const active = useScreenActive();
  const heading = useRef<HTMLHeadingElement>(null);
  const section = address.searchParams.get("section");
  const anchor = address.hash.slice(1);
  useEffect(() => {
    if (!anchor || !active) return;
    heading.current?.focus({ preventScroll: true });
    heading.current?.scrollIntoView({ block: "start" });
  }, [anchor, active]);
  if (!context) return null;
  const me = context.me;
  const available = visibleArticleGuides(me.sections, me);
  const selected = available.find((guide) => guide.id === section);
  const results = searchGuides(available, query, role);
  const article = selected?.article;
  const current = article?.topics?.find(
    (topic) => `${section}-${topic.id}` === anchor,
  );
  return (
    <div className="p23-help">
      {selected && article ? (
        <>
          <InstructionLink href="/help" className="text-link">
            {copy.allArticles}
          </InstructionLink>
          <Card title={article.title}>
            <ArticleView
              article={article}
              section={selected.id}
              current={current}
              heading={heading}
            />
            {selected.steps.length > 0 && (
              <details className="p23-help-tour">
                <summary>{copy.tours}</summary>
                <Steps steps={selected.steps} />
                <InstructionLink
                  href={withTour(
                    current?.href ??
                      article.topics?.[0]?.href ??
                      `/${selected.id}`,
                    selected.id,
                  )}
                >
                  {t.tour}
                </InstructionLink>
                {" · "}
                <InstructionLink
                  href={withTour(
                    current?.href ??
                      article.topics?.[0]?.href ??
                      `/${selected.id}`,
                    "shell",
                  )}
                >
                  {t.shellTour}
                </InstructionLink>
              </details>
            )}
          </Card>
        </>
      ) : (
        <>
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
          </div>
          <ul className="p23-article-list">
            {results.map((guide) => {
              const match = matchingTopic(guide.article, helpQuery(query));
              return (
                <li key={guide.id}>
                  <InstructionLink
                    href={helpAddress(guide.id, match ? match.id : undefined)}
                  >
                    {guide.title}
                    {match ? ` · ${match.title}` : ""}
                  </InstructionLink>
                </li>
              );
            })}
          </ul>
          {!results.length && <p role="status">{t.noHelp}</p>}
        </>
      )}
    </div>
  );
}

function withTour(href: string, tour: string) {
  const url = new URL(href, "https://platform.invalid");
  url.searchParams.set("help_tour", tour);
  return url.pathname + url.search;
}

function ArticleView({
  article,
  section,
  current,
  heading,
}: {
  article: Article;
  section: string;
  current?: Topic;
  heading: RefObject<HTMLHeadingElement | null>;
}) {
  return (
    <article className="p23-help-article" data-testid="help-article">
      <p>
        <RichText text={article.lead} />
      </p>
      <nav aria-label={copy.contents}>
        <ul className="p23-help-contents">
          {article.topics?.map((topic) => (
            <li key={topic.id}>
              <InstructionLink href={helpAddress(section, topic.id)}>
                {topic.title}
              </InstructionLink>
            </li>
          ))}
        </ul>
      </nav>
      {(current ? [current] : (article.topics ?? [])).map((topic) => (
        <section key={topic.id} className="p23-help-topic">
          <h3
            ref={topic === current ? heading : undefined}
            id={`${section}-${topic.id}`}
            tabIndex={-1}
          >
            {topic.title}
          </h3>
          {topic.overview && <HelpPicture shot={topic.overview} />}
          <InstructionLink href={topic.href} className="text-link">
            {topic.href.includes("?tab=") ? copy.openTab : copy.openScreen}
          </InstructionLink>
          <h4>{copy.audience}</h4>
          <p>
            <RichText text={topic.audience} />
          </p>
          <h4>{copy.source}</h4>
          <p>
            <RichText text={topic.source} />
          </p>
          <h4>{copy.fields}</h4>
          <HelpTable
            heading={copy.fields}
            head={[copy.field, copy.meaning]}
            rows={topic.fields}
          />
          <h4>{copy.scenarios}</h4>
          {topic.scenarios.map((scenario) => {
            const pictures = pictureGroups(scenario);
            return (
              <section key={scenario.id} id={`scenario-${scenario.id}`} className="p23-help-scenario">
                <h5>{scenario.title}</h5>
                <ol>
                  {scenario.steps.map((step, index) => (
                    <li key={index}>
                      <RichText text={step} />
                      {pictures.steps[index].map((shot) => (
                        <HelpPicture key={shot.id} shot={shot} />
                      ))}
                    </li>
                  ))}
                </ol>
                {pictures.after.map((shot) => (
                  <HelpPicture key={shot.id} shot={shot} />
                ))}
                {scenario.result && (
                  <div className="p23-help-callout">
                    <p><strong>{copy.result}</strong></p>
                    <p><RichText text={scenario.result} /></p>
                  </div>
                )}
              </section>
            );
          })}
          {topic.example && (
            <aside className="p23-help-callout">
              <h4>{copy.example}</h4>
              <p><RichText text={topic.example} /></p>
            </aside>
          )}
          {topic.mistakes && topic.mistakes.length > 0 && (
            <aside className="p23-help-callout">
              <h4>{copy.mistakes}</h4>
              <ul>
                {topic.mistakes.map((text) => (
                  <li key={text}><RichText text={text} /></li>
                ))}
              </ul>
            </aside>
          )}
          <h4>{copy.settings}</h4>
          <p>
            <RichText text={topic.settings} />
          </p>
          <h4>{copy.faq}</h4>
          <ul className="p23-help-faq">
            {typeof topic.faq === "string" ? (
              <li><RichText text={topic.faq} /></li>
            ) : topic.faq.map((item) => (
              <li key={item.q}>
                <strong><RichText text={item.q} /></strong>
                <p><RichText text={item.a} /></p>
              </li>
            ))}
          </ul>
          <h4>{copy.permissions}</h4>
          <p>
            <RichText text={topic.permissions} />
          </p>
        </section>
      ))}
      {(!current || section === "tables") &&
        article.sections.map((part) => (
          <section key={part.heading}>
            <h3>{part.heading}</h3>
            {part.paragraphs?.map((text) => (
              <p key={text}>
                <RichText text={text} />
              </p>
            ))}
            {part.table && <HelpTable heading={part.heading} {...part.table} />}
            {part.items && (
              <ul>
                {part.items.map((text) => (
                  <li key={text}>
                    <RichText text={text} />
                  </li>
                ))}
              </ul>
            )}
          </section>
        ))}
    </article>
  );
}

function HelpPicture({ shot }: { shot: Shot }) {
  const [open, setOpen] = useState(false);
  const size = pictureSize(shot.id);
  if (!size) return null;
  const phone = shot.mobile ? pictureSize(shot.id + "-m") : undefined;
  const picture = (loading?: "lazy") => (
    <picture>
      {phone && (
        <source
          media="(max-width: 480px)"
          srcSet={`/help/${shot.id}-m.webp`}
          width={phone.w}
          height={phone.h}
        />
      )}
      <img
        src={`/help/${shot.id}.webp`}
        width={size.w}
        height={size.h}
        loading={loading}
        alt={shot.target}
      />
    </picture>
  );
  return (
    <figure className="p23-help-picture">
      <button
        className="p23-help-picture-trigger"
        type="button"
        aria-haspopup="dialog"
        onClick={(event) => {
          event.currentTarget.focus();
          setOpen(true);
        }}
      >
        {picture("lazy")}
      </button>
      <figcaption>{shot.caption}</figcaption>
      <Dialog open={open} onOpenChange={setOpen} title={shot.target} description={shot.caption}>
        <div className="p23-help-picture-full" tabIndex={0} role="region" aria-label={shot.target}>
          {picture()}
        </div>
      </Dialog>
    </figure>
  );
}

function HelpTable({
  heading,
  head,
  rows,
}: {
  heading: string;
  head: readonly string[];
  rows: readonly (readonly string[])[];
}) {
  return (
    <div
      className="p23-help-table"
      role="region"
      aria-label={heading}
      tabIndex={0}
    >
      <table>
        <thead>
          <tr>
            {head.map((cell) => (
              <th key={cell} scope="col">
                {cell}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, index) => (
            <tr key={index}>
              {row.map((cell, i) => (
                <td key={i}>
                  <RichText text={cell} />
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Steps({ steps }: { steps: HelpStep[] }) {
  return (
    <ol className="p23-help-steps">
      {steps.map((step) => (
        <li key={step.title}>
          <strong>{step.title}</strong>
          <p>{step.text}</p>
          <InstructionLink href={step.path}>{t.showOnScreen}</InstructionLink>
        </li>
      ))}
    </ol>
  );
}

export function SectionHelp({
  section,
  address = "/",
}: {
  section: string;
  address?: string;
}) {
  const context = useExperience();
  const [tour, setTour] = useState<string | null>(null),
    [index, setIndex] = useState(0);
  const router = useRouter({ warn: false });
  const highlighted = useRef<HTMLElement | null>(null);
  const timers = useRef(new Set<number>());
  const suppress = useRef(new Set<string>());
  const guide = guides.find((g) => g.id === section);
  const target = context ? helpTopic(section, address, context.me) : null;
  const articleHref = helpAddress(target?.section ?? section, target?.tab);
  const steps =
    tour === "shell"
      ? shellSteps
      : (guides.find((g) => g.id === tour)?.steps ?? []);
  const progress = useMemo(
    () => context?.me.prefs.help_progress ?? {},
    [context?.me.prefs.help_progress],
  );
  useEffect(() => {
    if (!context || !guide || tour) return;
    const url = new URL(address, "https://platform.invalid");
    const requestedTour = url.searchParams.get("help_tour");
    if (
      requestedTour &&
      (requestedTour === "shell" || requestedTour === section)
    ) {
      const timer = setTimeout(() => {
        setTour(requestedTour);
        setIndex(0);
        url.searchParams.delete("help_tour");
        router?.history.replace(url.pathname + url.search + url.hash);
      }, 0);
      return () => clearTimeout(timer);
    }
    if (suppress.current.has(section) || !guide.steps.length) return;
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
  }, [context, guide, section, address, progress, router, tour]);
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
          onClick={() => {
            const screen = document.querySelector(".p23-route:not([hidden])");
            const selected = activeHelpTopic(
              section,
              address,
              context.me,
              screen,
            );
            context.go(helpAddress(selected.section, selected.tab));
          }}
        >
          <CircleHelp size={18} />
        </IconButton>
      </div>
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
            {index === steps.length - 1 && (
              <a
                href={articleHref}
                onClick={(event) => {
                  if (
                    event.metaKey ||
                    event.ctrlKey ||
                    event.shiftKey ||
                    event.altKey
                  )
                    return;
                  event.preventDefault();
                  finish("done");
                  context.go(articleHref);
                }}
              >
                {copy.detailed}
              </a>
            )}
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
