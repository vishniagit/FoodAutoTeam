import { terms, type TermId } from "../../i18n/terms";
import { Term } from "../../help/Term";
import { Fragment, useEffect, useRef, type ReactNode } from "react";
import { Button, Card } from "../../ui/primitives";
import { effectiveRoles, type Me } from "../../shell/model";
import {
  guideCopy as g,
  guidePictureGroups,
  visibleSteps,
  type GuideBlock,
} from "./guide-content";
import { useScreenAddress, useScreenActive } from "../../experience/address";
import { HelpPicture } from "../../help/HelpPicture";
import type { Shot } from "../../help/article";
import { InstructionLink, RichText } from "../../help/RichText";
import { platformGuideAddress } from "../../experience/section-routing";
import "./platform-guide.css";

/** Пошаговая инструкция по платформе для любой роли. */
export default function PlatformGuide({
  me,
}: {
  me: Pick<Me, "sections" | "roles"> &
    Partial<Pick<Me, "permissions">> &
    Partial<Pick<Me, "effective_roles">>;
}) {
  const steps = visibleSteps(me.sections, effectiveRoles(me), me.permissions);
  const root = useRef<HTMLDivElement>(null);
  const anchor = new URL(
    useScreenAddress(),
    "https://platform.invalid",
  ).hash.slice(1);
  const active = useScreenActive();
  useEffect(() => {
    if (!anchor.startsWith("guide-") || !active) return;
    const target = root.current?.querySelector<HTMLElement>(
      `#${CSS.escape(anchor)}`,
    );
    target?.focus({ preventScroll: true });
    target?.scrollIntoView({ block: "start" });
  }, [anchor, active]);
  return (
    <div className="platform-guide" data-p12-settings="guide" ref={root} lang="ru">
      <Card
        title={g.title}
        subtitle={g.updated}
        aside={<Button onClick={() => window.print()}>{g.print}</Button>}
      >
        <p>{g.lead}</p>
        <p>
          <InstructionLink href="/help">{g.articles}</InstructionLink>
        </p>
        <nav aria-label={g.contents} className="platform-guide-contents">
          <ol>
            {steps.map((step) => (
              <li key={step.id}>
                <InstructionLink
                  href={`${platformGuideAddress}#guide-${step.id}`}
                  className="text-link"
                >
                  {step.title}
                </InstructionLink>
              </li>
            ))}
          </ol>
        </nav>
      </Card>
      {steps.map((step) => {
        const pictures = guidePictureGroups(step);
        return (
          <div
            key={step.id}
            id={`guide-${step.id}`}
            className="platform-guide-step"
            tabIndex={-1}
          >
            <Card
              title={step.title}
              aside={
                step.link && (
                  <InstructionLink className="text-link" href={step.link.href}>
                    {g.open}: {step.link.label}
                  </InstructionLink>
                )
              }
            >
              <div className="platform-guide-body">
                {step.blocks.map((block, index) => (
                  <Fragment key={index}>
                    {renderBlock(block, pictures.blocks[index], step.id === "glossary")}
                  </Fragment>
                ))}
                {pictures.after.map((shot) => (
                  <HelpPicture key={shot.id} shot={shot} />
                ))}
              </div>
            </Card>
          </div>
        );
      })}
    </div>
  );
}

export function rich(text: string): ReactNode {
  return <RichText text={text} />;
}

function renderBlock(block: GuideBlock, pictures: Shot[][], glossary: boolean): ReactNode {
  if (block.kind === "p") return <p>{rich(block.text)}</p>;
  if (block.kind === "h") return <h3>{block.text}</h3>;
  if (block.kind === "table")
    return (
      <div className="platform-guide-table">
        <table>
          <thead>
            <tr>
              <th scope="col">{block.head[0]}</th>
              <th scope="col">{block.head[1]}</th>
            </tr>
          </thead>
          <tbody>
            {block.rows.map(([name, value], index) => {
              const term = glossary ? (Object.keys(terms) as TermId[]).find((id) => terms[id].label === name) : undefined;
              return (
              <tr key={name}>
                <td className="platform-guide-name">{term ? <Term id={term} /> : rich(name)}</td>
                <td>
                  {rich(value)}
                  {pictures[index].map((shot) => (
                    <HelpPicture key={shot.id} shot={shot} />
                  ))}
                </td>
              </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    );
  const items = block.items.map((item, index) => (
    <li key={index}>
      {rich(item)}
      {pictures[index].map((shot) => (
        <HelpPicture key={shot.id} shot={shot} />
      ))}
    </li>
  ));
  return block.kind === "ol" ? (
    <ol>{items}</ol>
  ) : (
    <ul className={block.kind === "check" ? "platform-guide-check" : undefined}>
      {items}
    </ul>
  );
}
