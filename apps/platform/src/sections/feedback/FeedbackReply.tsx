import { AIAvailabilityNotice, useAIAvailability } from "../../ui/AIAvailability";
import { system } from "../../i18n/system";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { MessageSquare, Sparkles } from "lucide-react";
import { api } from "../../api/client";
import { result } from "../../shell/model";
import { Button, Card, Checkbox, Select } from "../../ui/primitives";
import { date } from "../../lib/format";
import { f } from "./copy";
import { readyReplies, statusName, type Item, type Reply, type Template } from "./model";
import { type QueueEntry } from "./queue";
import { AiProgress } from "../../ui/AiProgress";
import { u22 } from "../../i18n/u22";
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
}) {
  const availability = useAIAvailability(item.kind === "question" ? "question_answer" : "review_reply",
    item.kind === "question" ? f.aiQuestion : f.aiReview, canWrite && !item.answered);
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
  const previous = latest.data?.job;
  return (
    <div className="stack p11-reply">
      <strong>{item.name}</strong>
      {item.sku_id && (
        <Button asChild variant="ghost">
          <a href={`/products/${encodeURIComponent(item.sku_id)}`}>
            {system.product}
          </a>
        </Button>
      )}
      <small className="muted">
        {date(item.created_at)} · {item.rating ?? f.unknown} ★
      </small>
      <Excerpt key={item.id} text={item.text || f.noText} expand={f.expand} collapse={f.collapse} />
      {item.answer && (
        <Card title={f.answer}>
          <p>{item.answer}</p>
        </Card>
      )}
      {canWrite && !item.answered ? (
        <>
          <Button
            icon={<Sparkles size={16} />}
            busy={!!progress && ["queued", "running", "starting", "waiting"].includes(progress.status)}
            disabled={busy || !availability.available}
            onClick={generate}
          >
            {f.ai}
          </Button>
          <AIAvailabilityNotice availability={availability} />
          {progress && (
            ["queued", "running", "starting", "waiting", "failed"].includes(progress.status) ? (
              <AiProgress
                phase={progress.status === "failed" ? "error" : progress.status === "running" ? "running" : "queued"}
                label={progress.status === "failed" ? undefined : `${f.ai}: ${statusName(progress.status)}`}
                error={progress.error}
                onRetry={availability.available ? generate : undefined}
                expected={u22.ai.typical}
              />
            ) : (
              <p role="status">
                {f.ai}: {statusName(progress.status)}
                {progress.error && <span> · {progress.error}</span>}
              </p>
            )
          )}
          {previous && (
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
          <Select
            label={f.insert}
            value={template}
            onChange={(code) => {
              setTemplate(code);
              const entry = templates.find((t) => t.code === code);
              if (entry)
                edit({
                  ...value,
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
          <label className="field">
            <span>{f.reply}</span>
            <textarea
              aria-label={f.reply}
              aria-describedby={`reply-check-hint-${item.id}`}
              rows={7}
              maxLength={5000}
              value={value.text}
              onChange={(e) =>
                edit({ ...value, text: e.target.value, reviewed: false })
              }
            />
          </label>
          {value.missing.length > 0 && (
            <p role="status">
              {f.missing}: {value.missing.join("; ")}
            </p>
          )}
          <p id={`reply-check-hint-${item.id}`} className="muted small">{f.human} Сверьте вариант товара и детали обращения, если начали с шаблона.</p>
          <label className="p11-check">
            <Checkbox
              label={f.reviewed}
              checked={value.reviewed}
              onChange={(reviewed) => edit({ ...value, reviewed })}
            />
            {f.reviewed}
          </label>
          <Button
            disabled={
              !canSend || busy || !readyReplies([item], { [item.id]: value })
            }
            onClick={send}
          >
            {f.prepare}
          </Button>
        </>
      ) : (
        <p className="muted">
          {item.answered ? f.statuses.answered : f.readonly}
        </p>
      )}
    </div>
  );
}
