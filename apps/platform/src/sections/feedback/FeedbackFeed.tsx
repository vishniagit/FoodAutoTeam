import { useEffect, useRef, useState, type ReactNode } from "react";
import { useVirtualizer } from "@tanstack/react-virtual";
import { ArrowDown, ArrowUp, Search } from "lucide-react";
import { ExplainValue } from "../../explain/ExplainValue";
import { countRequest } from "../../explain/operational";
import {
  ContextMenu,
  ContextMenuButton,
  objectActions,
} from "../../ui/ContextMenu";
import { requestObjectTask } from "../../ui/InteractionHost";
import { Button, Checkbox, Select } from "../../ui/primitives";
import { f } from "./copy";
import {
  ageHours,
  ageLabel,
  feedbackCounts,
  type Item,
  type Reply,
} from "./model";
import { Channel, Rating } from "./FeedbackReply";

export function FeedSummary({
  rows,
  now,
  liveWrites,
}: {
  rows: Item[];
  now: number;
  liveWrites?: boolean;
}) {
  const count = feedbackCounts(rows, now);
  return (
    <div className="p11-summary">
      <div>
        <span>{f.unanswered}</span>
        <strong>{count.open}</strong>
        <small>из {rows.length} загруженных</small>
      </div>
      <div>
        <span>Оценки 1–2</span>
        <strong>{count.low}</strong>
        <small>без ответа</small>
      </div>
      <div>
        <span>Ждут 24 ч и дольше</span>
        <strong>{count.waiting}</strong>
        <small>без ответа</small>
      </div>
      <div role="status" className="p11-mode">
        <b>
          {liveWrites === false
            ? "Пробный режим"
            : liveWrites
              ? "Рабочий режим"
              : "Режим не определён"}
        </b>
        <span>
          {liveWrites === false
            ? "Ответы не публикуются на площадке."
            : liveWrites
              ? "Отправка после проверки и подтверждения."
              : f.waitForMode}
        </span>
      </div>
    </div>
  );
}

export function Feed({
  rows,
  visible,
  search,
  setSearch,
  order,
  setOrder,
  selected,
  toggle,
  open,
  canWrite,
  canTask,
  now,
  replies,
  detail,
  more,
}: {
  rows: Item[];
  visible: Item[];
  search: string;
  setSearch: (value: string) => void;
  order: string;
  setOrder: (value: string) => void;
  selected: Item[];
  toggle: (item: Item, v: boolean) => void;
  open: (item: Item) => void;
  canWrite: boolean;
  canTask: boolean;
  now: number;
  replies: Record<string, Reply>;
  detail: (item: Item, next?: () => void) => ReactNode;
  more: ReactNode;
}) {
  const scroll = useRef<HTMLDivElement>(null);
  const editor = useRef<HTMLDivElement>(null);
  const queue = useRef<HTMLDivElement>(null);
  const [focus, setFocus] = useState("");
  const active = visible.find((item) => item.id === focus) ?? visible[0];
  const current = visible.indexOf(active);
  const remaining = [
    ...visible.slice(current + 1),
    ...visible.slice(0, Math.max(current, 0)),
  ];
  const next =
    remaining.find((row) => !row.answered && !replies[row.id]?.reviewed) ??
    remaining.find((row) => !row.answered);
  const virtual = useVirtualizer({
    count: visible.length,
    getScrollElement: () => scroll.current,
    estimateSize: () => 110,
    overscan: 4,
    getItemKey: (i) => visible[i].id,
  });
  useEffect(() => {
    if (current >= 0) virtual.scrollToIndex(current, { align: "auto" });
  }, [current, virtual]);
  function show(item: Item) {
    setFocus(item.id);
    if (
      editor.current &&
      queue.current &&
      Math.abs(
        editor.current.getBoundingClientRect().top -
          queue.current.getBoundingClientRect().top,
      ) > 40
    ) {
      editor.current.focus({ preventScroll: true });
      editor.current.scrollIntoView({ block: "start" });
    }
  }
  return (
    <div className="p11-inbox">
      <div className="p11-columns">
        <div className="p11-queue" ref={queue} tabIndex={-1}>
          <div className="p11-queue-title">
            <h2>Очередь</h2>
            <Select
              label="Порядок обращений"
              options={[
                { value: "open", label: "Сначала без ответа" },
                { value: "oldest", label: "Сначала старые" },
                { value: "latest", label: "Сначала новые" },
                { value: "lowest", label: "По оценке ↑" },
              ]}
              value={order}
              onChange={(v) => {
                setOrder(v);
                setFocus("");
              }}
            />
          </div>
          <label className="p11-search">
            <Search size={16} aria-hidden="true" />
            <input
              type="search"
              value={search}
              maxLength={128}
              aria-label="Поиск по загруженным обращениям"
              placeholder="Товар, артикул или текст"
              onChange={(e) => {
                setSearch(e.target.value);
                setFocus("");
              }}
            />
          </label>
          <small className="muted">
            Показано {visible.length} из {rows.length} загруженных
          </small>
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
                const item = visible[v.index];
                const hours = ageHours(item, now);
                const draft = replies[item.id];
                const checked = selected.some((s) => s.id === item.id);
                const href = `/feedback?selected=${encodeURIComponent(item.id)}`;
                return (
                  <ContextMenu
                    key={item.id}
                    label={item.name}
                    actions={objectActions({
                      open: () => show(item),
                      preview: () => open(item),
                      edit:
                        canWrite && !item.answered
                          ? () => open(item)
                          : undefined,
                      code: item.id,
                      href,
                      task: canTask
                        ? () =>
                            requestObjectTask({
                              title: item.name,
                              href,
                              sku: item.sku_id ?? undefined,
                            })
                        : undefined,
                    })}
                  >
                    <div
                      role="listitem"
                      className="p11-row"
                      data-interaction-row
                      data-current={active?.id === item.id}
                      data-index={v.index}
                      ref={virtual.measureElement}
                      style={{ transform: `translateY(${v.start}px)` }}
                    >
                      <div className="p11-row-top">
                        {canWrite && !item.answered && (
                          <Checkbox
                            label={`${f.select}: ${item.name}`}
                            checked={checked}
                            disabled={!checked && selected.length >= 100}
                            onChange={(value) => toggle(item, value)}
                          />
                        )}
                        <Channel item={item} />
                        <button
                          className="p11-product"
                          title={item.name}
                          aria-current={item.id === active?.id}
                          onClick={() => show(item)}
                        >
                          {item.name}
                        </button>
                        {!item.answered && hours !== null && (
                          <span className={hours >= 24 ? "p11-delay" : ""}>
                            {ageLabel(hours)}
                          </span>
                        )}
                        <ContextMenuButton />
                      </div>
                      <p className="p11-excerpt" title={item.text || f.noText}>
                        {item.text || f.noText}
                      </p>
                      <div className="p11-row-bottom">
                        <Rating item={item} />
                        <ExplainValue
                          request={countRequest("feedback", {
                            record_id: item.id,
                          })}
                          attention={item.attention}
                        >
                          {item.answered
                            ? f.statuses.answered
                            : draft?.text
                              ? draft.reviewed && draft.version === item.version
                                ? "Проверен"
                                : f.statuses.draft
                              : f.unanswered}
                        </ExplainValue>
                        <Button
                          variant="ghost"
                          size="compact"
                          onClick={() => open(item)}
                        >
                          {item.answered
                            ? f.viewAnswer
                            : canWrite
                              ? f.open
                              : "Открыть"}
                        </Button>
                      </div>
                    </div>
                  </ContextMenu>
                );
              })}
            </div>
          </div>
          {more}
          {active && (
            <Button
              variant="ghost"
              className="p11-jump"
              icon={<ArrowUp size={16} />}
              onClick={() => show(active)}
            >
              К обращению
            </Button>
          )}
        </div>
        <div className="p11-detail" ref={editor} tabIndex={-1}>
          {active ? (
            <>
              <Button
                className="p11-jump"
                variant="ghost"
                icon={<ArrowDown size={16} />}
                onClick={() => {
                  queue.current?.focus({ preventScroll: true });
                  queue.current?.scrollIntoView({ block: "start" });
                }}
              >
                К очереди
              </Button>
              {detail(active, next ? () => show(next) : undefined)}
            </>
          ) : (
            <div className="p11-nothing">
              <strong>Совпадений среди загруженных обращений нет</strong>
              <Button onClick={() => setSearch("")}>Сбросить поиск</Button>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
