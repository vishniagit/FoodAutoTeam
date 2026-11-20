import { adSearchCopy as c } from "./copy";
import { minusChanges } from "./model";
import "./ads-search.css";

export function MinusPreview({ before, after }: { before: string[]; after: string[] }) {
  const { added, removed } = minusChanges(before, after);
  const additions = new Set(added);
  return <div className="ms3-minus-preview">
    <strong>{c.minusCount(before.length, after.length, added.length, removed.length)}</strong>
    {after.length || removed.length ? <ul>
      {after.map(term => <li key={term} className={additions.has(term) ? "ms3-minus-added" : undefined}>
        {additions.has(term) && <b>+ </b>}{term}
      </li>)}
      {removed.map(term => <li key={term} className="ms3-minus-removed"><b>− </b><del>{term}</del></li>)}
    </ul> : <p>{c.none}</p>}
  </div>;
}
