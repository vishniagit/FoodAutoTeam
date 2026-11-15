import { Fragment, type ReactNode } from "react";
import { safeMarkdownLink } from "./assistant-model";

function inline(text: string): ReactNode[] {
  return text
    .split(/(\*\*[^*]+\*\*|`[^`]+`|\[[^\]]+\]\([^)]+\))/g)
    .map((part, i) => {
      if (part.startsWith("**") && part.endsWith("**"))
        return <strong key={i}>{part.slice(2, -2)}</strong>;
      if (part.startsWith("`") && part.endsWith("`"))
        return <code key={i}>{part.slice(1, -1)}</code>;
      const link = /^\[([^\]]+)\]\(([^)]+)\)$/.exec(part);
      if (link) {
        const href = safeMarkdownLink(link[2]);
        return href ? (
          <a key={i} href={href} target="_blank" rel="noopener noreferrer">
            {link[1]}
          </a>
        ) : (
          <Fragment key={i}>{link[1]}</Fragment>
        );
      }
      return <Fragment key={i}>{part}</Fragment>;
    });
}
/** A deliberately small Markdown renderer: raw HTML stays escaped React text. */
export function Markdown({ text }: { text: string }) {
  const blocks = text.split(/(```[^\n]*\n[\s\S]*?(?:```|$))/g);
  return (
    <div className="assistant-markdown">
      {blocks.map((block, index) => {
        if (block.startsWith("```"))
          return (
            <pre key={index}>
              <code>
                {block.replace(/^```[^\n]*\n/, "").replace(/```$/, "")}
              </code>
            </pre>
          );
        const rows = block.split("\n"),
          elements: ReactNode[] = [];
        for (let i = 0; i < rows.length; i++) {
          const row = rows[i];
          if (/^[-*] /.test(row) || /^\d+\. /.test(row)) {
            const ordered = /^\d+\. /.test(row),
              items: ReactNode[] = [];
            const pattern = ordered ? /^\d+\. / : /^[-*] /;
            while (i < rows.length && pattern.test(rows[i])) {
              items.push(
                <li key={i}>{inline(rows[i].replace(pattern, ""))}</li>,
              );
              i++;
            }
            i--;
            elements.push(
              ordered ? <ol key={i}>{items}</ol> : <ul key={i}>{items}</ul>,
            );
          } else if (/^#{1,6} /.test(row))
            elements.push(
              <h3 key={i}>{inline(row.replace(/^#{1,6} /, ""))}</h3>,
            );
          else if (row.trim()) elements.push(<p key={i}>{inline(row)}</p>);
        }
        return <Fragment key={index}>{elements}</Fragment>;
      })}
    </div>
  );
}
