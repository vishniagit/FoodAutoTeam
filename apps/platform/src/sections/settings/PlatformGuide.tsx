import { Fragment, type ReactNode } from "react";
import { Card } from "../../ui/primitives";
import { effectiveRoles, type Me } from "../../shell/model";
import { guideCopy as g, visibleSteps, type GuideBlock } from "./guide-content";
import "./platform-guide.css";

/** «Настройки → Инструкция»: пошаговая инструкция по платформе для любой роли. */
export default function PlatformGuide({ me }: { me: Pick<Me, "sections" | "roles"> & Partial<Pick<Me, "effective_roles">> }) {
  const steps = visibleSteps(me.sections, effectiveRoles(me));
  const go = (id: string) =>
    document.getElementById(`guide-${id}`)?.scrollIntoView({ block: "start", behavior: "smooth" });
  return (
    <div className="platform-guide" lang="ru">
      <Card title={g.title} subtitle={g.updated}>
        <p>{g.lead}</p>
        <nav aria-label={g.contents} className="platform-guide-contents">
          <ol>
            {steps.map((step) => (
              <li key={step.id}>
                <button type="button" className="text-link" onClick={() => go(step.id)}>
                  {step.title}
                </button>
              </li>
            ))}
          </ol>
        </nav>
      </Card>
      {steps.map((step) => (
        <div key={step.id} id={`guide-${step.id}`} className="platform-guide-step">
          <Card
            title={step.title}
            aside={step.link && <a className="text-link" href={step.link.href}>{g.open}: {step.link.label}</a>}
          >
            <div className="platform-guide-body">
              {step.blocks.map((block, index) => (
                <Fragment key={index}>{renderBlock(block)}</Fragment>
              ))}
            </div>
          </Card>
        </div>
      ))}
    </div>
  );
}

/** «**слово**» → жирное слово; остальной текст как есть. */
export function rich(text: string): ReactNode {
  return text.split(/(\*\*[^*]+\*\*)/g).map((part, index) =>
    part.startsWith("**") && part.endsWith("**") ? <strong key={index}>{part.slice(2, -2)}</strong> : part,
  );
}

function renderBlock(block: GuideBlock): ReactNode {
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
            {block.rows.map(([name, value]) => (
              <tr key={name}>
                <td className="platform-guide-name">{name}</td>
                <td>{value}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    );
  const items = block.items.map((item, index) => <li key={index}>{rich(item)}</li>);
  return block.kind === "ol" ? <ol>{items}</ol> : <ul className={block.kind === "check" ? "platform-guide-check" : undefined}>{items}</ul>;
}
