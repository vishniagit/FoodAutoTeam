import { SidePanel } from "./SidePanel";
import { Button } from "./primitives";
import type { BlockDescription } from "../experience/block-catalog";
import {
  blockCopy as t,
  evidenceText,
  type BlockEvidence,
} from "./BlockMenu-model";
export function BlockMenuPanel({
  block,
  evidence,
  period,
  mode,
  close,
  detail,
  go,
}: {
  block: BlockDescription;
  evidence?: BlockEvidence;
  period: string;
  mode: "how" | "what";
  close: () => void;
  detail?: string;
  go: (href: string) => void;
}) {
  const issues = [
    ...new Set([
      ...evidenceText(evidence?.issues),
      ...evidenceText(evidence?.reason),
    ]),
  ];
  const basis = [
    ...new Set(
      [
        evidence?.basis,
        evidence?.source,
        evidence?.calculation,
        evidence?.notes,
      ].flatMap(evidenceText),
    ),
  ];
  return (
    <SidePanel
      open
      close={close}
      title={mode === "how" ? t.how : t.what}
      description={`${block.title} · ${period}`}
      className="block-menu-panel"
    >
      <div className="stack">
        <h2>{block.title}</h2>
        <p className="small muted">{period}</p>
        <div>
          <h3>{t.purpose}</h3>
          <p>{block.what}</p>
          {mode === "how" && <p>{block.how}</p>}
        </div>
        {mode === "how" && (
          <>
            <p className="block-menu-completeness" role="status">
              {evidence?.complete === true
                ? t.full
                : evidence?.complete === false || issues.length
                  ? `${t.partial} ${issues.join("; ") || t.noReason}`
                  : t.unknown}
            </p>
            {basis.length > 0 && (
              <div>
                <h3>{t.basis}</h3>
                {basis.map((line, index) => (
                  <p key={index}>{line}</p>
                ))}
              </div>
            )}
            <div>
              <h3>{t.source}</h3>
              <ul>
                {block.sources.map((source) => (
                  <li key={source.href}>
                    <a
                      href={source.href}
                      onClick={(event) => {
                        event.preventDefault();
                        go(source.href);
                      }}
                    >
                      {source.title}
                    </a>
                  </li>
                ))}
              </ul>
            </div>
            <div>
              <h3>{t.refresh}</h3>
              <p>{block.refresh}</p>
            </div>
          </>
        )}
        {detail && <Button onClick={() => go(detail)}>{t.detail}</Button>}
      </div>
    </SidePanel>
  );
}
