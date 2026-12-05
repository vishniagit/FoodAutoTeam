import { ExplainValue } from "../../explain/ExplainValue";
import { countRequest } from "../../explain/operational";
import { MarketplaceTag } from "../../ui/primitives";
import { useRef } from "react";
import {
  ContextMenu,
  ContextMenuButton,
  objectActions,
} from "../../ui/ContextMenu";
import { requestObjectTask } from "../../ui/InteractionHost";
import { useVirtualizer } from "@tanstack/react-virtual";
import { Button, Checkbox } from "../../ui/primitives";
import { date } from "../../lib/format";
import { f } from "./copy";
import { deadlineLabel, type Item } from "./model";
import { Photo } from "./FeedbackReply";

export function Feed({
  rows,
  selected,
  toggle,
  open,
  canWrite,
  canTask,
}: {
  rows: Item[];
  selected: Item[];
  toggle: (item: Item, v: boolean) => void;
  open: (item: Item) => void;
  canWrite: boolean;
  canTask: boolean;
}) {
  const scroll = useRef<HTMLDivElement>(null);
  const virtual = useVirtualizer({
    count: rows.length,
    getScrollElement: () => scroll.current,
    estimateSize: () => 148,
    overscan: 4,
    getItemKey: (i) => rows[i].id,
  });
  return (
    <div
      ref={scroll}
      className="p11-feed"
      role="region"
      aria-label={f.feed}
      tabIndex={0}
    >
      <div
        className="p11-virtual"
        role="list"
        style={{ height: virtual.getTotalSize() }}
      >
        {virtual.getVirtualItems().map((v) => {
          const item = rows[v.index];
          return (
            <ContextMenu
              key={item.id}
              label={item.name}
              actions={objectActions({
                open: () => open(item),
                preview: () => open(item),
                edit: canWrite && !item.answered ? () => open(item) : undefined,
                code: item.id,
                href: `/feedback?selected=${encodeURIComponent(item.id)}`,
                task: canTask
                  ? () =>
                      requestObjectTask({
                        title: item.name,
                        href: `/feedback?selected=${encodeURIComponent(item.id)}`,
                        sku: item.sku_id ?? undefined,
                      })
                  : undefined,
              })}
            >
              <div
                role="listitem"
                className="p11-row"
                data-interaction-row
                data-index={v.index}
                ref={virtual.measureElement}
                key={item.id}
                style={{ transform: `translateY(${v.start}px)` }}
              >
                <div className="p11-row-top">
                  <ContextMenuButton />
                  {canWrite && !item.answered && (
                    <Checkbox
                      label={`${f.select}: ${item.name}`}
                      checked={selected.some((s) => s.id === item.id)}
                      onChange={(checked) => toggle(item, checked)}
                    />
                  )}
                  <MarketplaceTag market={item.provider} />
                  <span className="small">
                    {item.kind === "review" ? f.review : f.question}
                  </span>
                  <span
                    title={
                      item.rating == null
                        ? f.noRating
                        : `${f.rating}: ${item.rating}`
                    }
                    className="p11-rating"
                  >
                    {item.rating == null
                      ? f.unknown
                      : `${"★".repeat(item.rating)}${"☆".repeat(5 - item.rating)}`}
                  </span>
                  <time className="muted small" dateTime={item.created_at}>
                    {date(item.created_at)}
                  </time>
                  <ExplainValue request={countRequest("feedback", { record_id: item.id })} attention={item.attention}>
                    {item.answered ? f.statuses.answered : f.unanswered}
                  </ExplainValue>
                </div>
                <div className="p11-row-content">
                  <Photo item={item} />
                  <div className="p11-row-body">
                    <button className="p11-product" onClick={() => open(item)}>
                      {item.name}
                    </button>
                    <p
                      className="p11-excerpt"
                      title={item.text || f.noText}>
                      {item.text || f.unknown}
                    </p>
                    <div className="row-between">
                      <Button
                        variant="ghost"
                        size="compact"
                        onClick={() => open(item)}
                      >
                        {item.answered ? f.viewAnswer : f.open}
                      </Button>
                      {!item.answered && item.deadline && (
                        <small
                          title={
                            item.deadline
                              ? date(item.deadline)
                              : f.deadlineMissing
                          }
                        >
                          {f.deadline}: {deadlineLabel(item)}
                        </small>
                      )}
                    </div>
                  </div>
                </div>
              </div>
            </ContextMenu>
          );
        })}
      </div>
    </div>
  );
}
