import { SectionCard as Card } from "./SectionCard";
import { useState, type ReactNode } from "react";
import { Button, Badge, EmptyState } from "../../ui/primitives";
import { Inspector, Dialog } from "../../ui/overlays";
import { text, type Row } from "../../ui/Operations";
import { n11 as t } from "../../i18n/n11";
import { toggleComparison } from "./research-model";
import { dateValue } from "./model";
export const packagingImage = (p: Row) =>
  `/api/v3/packaging/design/assets/${encodeURIComponent(text(p.result_asset_id))}/image`;
export default function PackagingGallery({
  items,
  render,
  start,
}: {
  items: Row[];
  render: (p: Row, close: () => void) => ReactNode;
  start: () => void;
}) {
  const [focused, setFocused] = useState<Row | null>(null),
    [chosen, setChosen] = useState<Row[]>([]),
    [compare, setCompare] = useState(false);
  const current = (p: Row) => items.find((r) => r.id === p.id) ?? p;
  function toggle(p: Row) {
    const ids = toggleComparison(
      chosen.map((r) => text(r.id)),
      text(p.id),
    );
    setChosen(
      ids.map((id) => (id === p.id ? p : chosen.find((r) => r.id === id)!)),
    );
  }
  return (
    <section className="stack" data-n11-gallery>
      <div className="row-between np-wrap">
        <h3>{t.gallery}</h3>
        <Button disabled={chosen.length < 2} onClick={() => setCompare(true)}>
          {t.compare} · {chosen.length}/3
        </Button>
      </div>
      <p className="muted">{t.compareHint}</p>
      {!items.length && (
        <EmptyState
          title={t.noVariants}
          reason={t.noVariantsReason}
          action={<Button onClick={start}>{t.brief}</Button>}
        />
      )}
      <div className="n11-cards">
        {items.map((p) => (
          <Card key={text(p.id)} title={text(p.title)}>
            <button
              className="n11-preview"
              aria-label={`${t.open}: ${text(p.title)}`}
              onClick={() => setFocused(p)}
            >
              <img src={packagingImage(p)} alt={text(p.title)} loading="lazy" />
            </button>
            <Badge>{t.states[text(p.status)] ?? text(p.status)}</Badge>
            <p className="muted">
              {t.author}: {text(p.creator, t.unknownAuthor)} · {t.version}{" "}
              {text(p.version)}
            </p>
            <small>{dateValue(p.created_at)}</small>
            <Button
              aria-pressed={chosen.some((r) => r.id === p.id)}
              disabled={
                !chosen.some((r) => r.id === p.id) && chosen.length >= 3
              }
              onClick={() => toggle(p)}
            >
              {chosen.some((r) => r.id === p.id)
                ? t.removeCompare
                : t.addCompare}
            </Button>
          </Card>
        ))}
      </div>
      <Inspector
        open={!!focused}
        onOpenChange={(v) => {
          if (!v) setFocused(null);
        }}
        title={text(focused?.title, t.decision)}
      >
        {focused && render(current(focused), () => setFocused(null))}
      </Inspector>
      <Dialog
        open={compare}
        onOpenChange={setCompare}
        title={t.compare}
        description={t.compareHint}
      >
        <div className="n11-comparison">
          {chosen.map(current).map((p) => (
            <figure key={text(p.id)}>
              <img src={packagingImage(p)} alt={text(p.title)} />
              <figcaption>
                <strong>{text(p.title)}</strong>
                <p>
                  {t.states[text(p.status)]} · {t.version} {text(p.version)}
                </p>
                <p>{text(p.creator, t.unknownAuthor)}</p>
                <Button
                  onClick={() => {
                    setCompare(false);
                    setFocused(p);
                  }}
                >
                  {t.open}
                </Button>
              </figcaption>
            </figure>
          ))}
        </div>
      </Dialog>
    </section>
  );
}
