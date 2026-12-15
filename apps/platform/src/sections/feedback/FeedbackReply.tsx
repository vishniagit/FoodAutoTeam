import {
  AIAvailabilityNotice,
  useAIAvailability,
} from "../../ui/AIAvailability";
import { system } from "../../i18n/system";
import { useId, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ArrowRight, MessageSquare, Sparkles } from "lucide-react";
import { api } from "../../api/client";
import { result } from "../../shell/model";
import { Button, Card, Checkbox, Select } from "../../ui/primitives";
import { date } from "../../lib/format";
import { f } from "./copy";
import {
  ageHours,
  ageLabel,
  deadlineLabel,
  marketName,
  productReviews,
  readyReplies,
  statusName,
  type Item,
  type Reply,
  type Template,
} from "./model";
import { type QueueEntry } from "./queue";
import { AiProgress } from "../../ui/AiProgress";
import { u22 } from "../../i18n/u22";
import { requestObjectTask } from "../../ui/InteractionHost";
import { Excerpt } from "../../ui/Excerpt";

export function Photo({ item }: { item: Item }) {
  const [failed, setFailed] = useState(false);
  return item.photo_url && !failed ? (
    <img
      className="p11-photo"
      src={item.photo_url}
      alt=""
      loading="lazy"
      referrerPolicy="no-referrer"
      onError={() => setFailed(true)}
    />
  ) : (
    <span className="p11-photo p11-photo-empty" title={f.photoMissing}>
      <MessageSquare size={20} aria-hidden="true" />
    </span>
  );
}

export function Channel({ item }: { item: Item }) {
  const name = marketName(item.provider);
  return (
    <span
      className={`p11-channel p11-${item.provider}`}
      title={name}
      role="img"
      aria-label={name}
    >
      {{ wb: "WB", ozon: "O", ym: "Я" }[item.provider]}
    </span>
  );
}

export function Rating({ item }: { item: Item }) {
  if (item.kind === "question") return <span>{f.question}</span>;
  if (item.rating == null) return <span title={f.noRating}>Без оценки</span>;
  return (
    <span
      className="p11-rating"
      role="img"
      aria-label={`Оценка ${item.rating} из 5`}
    >
      {[1, 2, 3, 4, 5].map((i) => (
        <span key={i} data-filled={i <= item.rating!} aria-hidden="true">
          ★
        </span>
      ))}
    </span>
  );
}

function ProductContext({
  rows,
  item,
  canTask,
}: {
  rows: Item[];
  item: Item;
  canTask: boolean;
}) {
  const data = productReviews(rows, item);
  if (!data.total && !canTask) return null;
  return (
    <div className="p11-related">
      {data.total > 0 && (
        <>
          <strong>Отзывы об этом товаре среди загруженных</strong>
          {[
            [f.unanswered, data.open, data.total],
            ["Оценки 1–2", data.low, data.rated],
          ].map(([label, count, total]) => (
            <div className="p11-breakdown" key={label}>
              <span>{label}</span>
              <span aria-hidden="true">
                <i
                  style={{
                    width: total
                      ? `${(100 * Number(count)) / Number(total)}%`
                      : "0%",
                  }}
                />
              </span>
              <b>{total ? `${count} из ${total}` : "Нет оценок"}</b>
            </div>
          ))}
        </>
      )}
      {canTask && (
        <button
          className="p11-task"
          onClick={() =>
            requestObjectTask({
              title: `Разобрать обращение · ${item.name}`,
              href: `/feedback?selected=${encodeURIComponent(item.id)}`,
              sku: item.sku_id ?? undefined,
            })
          }
        >
          Создать задачу по обращению{" "}
          <ArrowRight size={16} aria-hidden="true" />
        </button>
      )}
    </div>
  );
}

export function ReplyEditor({
  item,
  reply,
  edit,
  templates,
  canWrite,
  canSend,
  generate,
  send,
  busy,
  progress,
  rows,
  now,
  canTask,
  liveWrites,
  next,
}: {
  item: Item;
  reply?: Reply;
  edit: (v: Reply) => void;
  templates: Template[];
  canWrite: boolean;
  canSend: boolean;
  generate: () => void;
  send: () => void;
  busy: boolean;
  progress?: QueueEntry;
  rows?: Item[];
  now: number;
  canTask: boolean;
  liveWrites?: boolean;
  next?: () => void;
}) {
  const availability = useAIAvailability(
    item.kind === "question" ? "question_answer" : "review_reply",
    item.kind === "question" ? f.aiQuestion : f.aiReview,
    canWrite && !item.answered,
  );
  const [template, setTemplate] = useState("none");
  const latest = useQuery({
    queryKey: ["platform", "feedback", "latest", item.id],
    enabled: canWrite,
    queryFn: () =>
      result(
        api.GET("/v3/feedback/{identity}/draft", {
          params: { path: { identity: item.id } },
        }),
      ),
  });
  const value: Reply = reply ?? {
    text: "",
    reviewed: false,
    version: item.version,
    missing: [],
  };
  const previous = progress?.job ?? latest.data?.job;
  const hint = useId();
  const hours = ageHours(item, now);
  const stale = value.version !== item.version;
  return (
    <div className="stack p11-reply">
      <div className="p11-heading">
        {item.photo_url ? <Photo item={item} /> : <Channel item={item} />}
        <div>
          <strong>{item.name}</strong>
          <div className="p11-meta">
            <span>{marketName(item.provider)}</span>
            {item.sku_id ? (
              <a href={`/products/${encodeURIComponent(item.sku_id)}`}>
                {item.external_sku
                  ? `SKU ${item.external_sku}`
                  : system.product}
              </a>
            ) : (
              item.external_sku && <span>SKU {item.external_sku}</span>
            )}
            <time dateTime={item.created_at}>{date(item.created_at)}</time>
          </div>
        </div>
        {!item.answered && hours !== null && (
          <span className="p11-age" data-warn={hours >= 24 || item.overdue}>
            {hours ? `Ждёт ответа ${ageLabel(hours)}` : "Меньше часа"}
          </span>
        )}
      </div>
      <div className="p11-meta">
        <Rating item={item} />
        {!item.answered && item.deadline && (
          <span title={date(item.deadline)}>
            {f.deadline}: {deadlineLabel(item, now)}
          </span>
        )}
      </div>
      <Excerpt
        key={item.id}
        text={item.text || f.noText}
        expand={f.expand}
        collapse={f.collapse}
      />
      {rows && <ProductContext rows={rows} item={item} canTask={canTask} />}
      {item.answer && (
        <Card title={f.answer}>
          <p>{item.answer}</p>
        </Card>
      )}
      {canWrite && !item.answered ? (
        <>
          <div className="p11-draft-heading">
            <strong>Черновик ответа</strong>
            <Button
              variant="ghost"
              size="compact"
              icon={<Sparkles size={16} />}
              busy={
                !!progress &&
                ["queued", "running", "starting", "waiting"].includes(
                  progress.status,
                )
              }
              disabled={busy || !availability.available}
              onClick={generate}
            >
              {f.ai}
            </Button>
          </div>
          <AIAvailabilityNotice availability={availability} />
          {progress &&
            (["queued", "running", "starting", "waiting", "failed"].includes(
              progress.status,
            ) ? (
              <AiProgress
                phase={
                  progress.status === "failed"
                    ? "error"
                    : progress.status === "running"
                      ? "running"
                      : "queued"
                }
                label={
                  progress.status === "failed"
                    ? undefined
                    : `${f.ai}: ${statusName(progress.status)}`
                }
                error={progress.error}
                onRetry={availability.available ? generate : undefined}
                expected={u22.ai.typical}
              />
            ) : (
              <p role="status">
                {f.ai}: {statusName(progress.status)}
                {progress.error && <span> · {progress.error}</span>}
              </p>
            ))}
          {previous &&
            (!progress ||
              (previous.status === "done" &&
                previous.result?.text !== value.text)) && (
              <div className="small">
                <span>
                  {f.ai}: {statusName(previous.status)}
                </span>
                {previous.error && <p role="alert">{previous.error}</p>}
                {previous.status === "done" &&
                  typeof previous.result?.text === "string" && (
                    <Button
                      variant="ghost"
                      onClick={() =>
                        edit({
                          ...value,
                          version: item.version,
                          text: String(previous.result!.text),
                          reviewed: false,
                          missing: Array.isArray(previous.result?.missing)
                            ? previous.result.missing.filter(
                                (v): v is string => typeof v === "string",
                              )
                            : [],
                        })
                      }
                    >
                      {f.ready}
                    </Button>
                  )}
              </div>
            )}
          {stale && (
            <p role="alert">
              {f.conflict} Измените черновик и проверьте его повторно.
            </p>
          )}
          <label className="field">
            <span className="sr-only">{f.reply}</span>
            <textarea
              aria-label={f.reply}
              aria-describedby={hint}
              placeholder="Напишите ответ или выберите шаблон"
              rows={4}
              maxLength={5000}
              value={value.text}
              onChange={(e) =>
                edit({
                  ...value,
                  version: item.version,
                  text: e.target.value,
                  reviewed: false,
                })
              }
            />
          </label>
          {value.missing.length > 0 && (
            <p role="status">
              {f.missing}: {value.missing.join("; ")}
            </p>
          )}
          {templates.some((t) => t.active) && (
            <div className="p11-template">
              <Select
                label={f.insert}
                value={template}
                onChange={(code) => {
                  setTemplate(code);
                  const entry = templates.find((t) => t.code === code);
                  if (entry)
                    edit({
                      ...value,
                      version: item.version,
                      text: entry.text,
                      reviewed: false,
                      missing: [],
                    });
                }}
                options={[
                  { value: "none", label: f.noTemplate },
                  ...templates
                    .filter((t) => t.active)
                    .map((t) => ({ value: t.code, label: t.title })),
                ]}
              />
              <small className="muted">{f.replace}</small>
            </div>
          )}
          <p id={hint} className="muted small">
            {f.human} Сверьте вариант товара и детали обращения, если начали с
            шаблона.
          </p>
          <label className="p11-check">
            <Checkbox
              disabled={stale || value.text.trim().length < 2}
              label={f.reviewed}
              checked={!stale && value.reviewed}
              onChange={(reviewed) => edit({ ...value, reviewed })}
            />
            {f.reviewed}
          </label>
          {liveWrites === false && (
            <small className="muted">{f.notPublished}</small>
          )}
          <div className="p11-submit">
            {next && (
              <Button
                variant="ghost"
                onClick={next}
                title="Текст сохранится до выхода из раздела"
              >
                К следующему
              </Button>
            )}
            <Button
              variant="primary"
              disabled={
                !canSend || busy || !readyReplies([item], { [item.id]: value })
              }
              onClick={send}
            >
              {f.prepare}
            </Button>
          </div>
        </>
      ) : (
        <p className="muted">
          {item.answered ? f.statuses.answered : f.readonly}
          {next && (
            <Button variant="ghost" onClick={next}>
              {system.nextUnanswered}
            </Button>
          )}
        </p>
      )}
    </div>
  );
}
