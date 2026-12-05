import { AIAvailabilityNotice, useAIAvailability } from "../ui/AIAvailability";
import { effectiveRoles } from "./model";
import { v6 } from "../i18n/v6";
import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Sparkles,
  History,
  Copy,
  Send,
  ThumbsDown,
  ThumbsUp,
  Trash2,
} from "lucide-react";
import { toast } from "sonner";
import { api } from "../api/client";
import { Button, EmptyState, IconButton, Skeleton } from "../ui/primitives";
import { AiProgress } from "../ui/AiProgress";
import { u22 } from "../i18n/u22";
import { SidePanel } from "../ui/SidePanel";
import { Dialog, Menu } from "../ui/overlays";
import { mobileCopy as t } from "../i18n/mobile";
import { type Me, result } from "./model";
import {
  assistantPage,
  conversations,
  messages,
  object,
  string,
  type Message,
} from "./assistant-model";
import { Markdown } from "./Markdown";

const key = ["platform", "assistant"] as const;
export default function Assistant({
  me,
  open,
  close,
  pathname,
  title,
}: {
  me: Me;
  open: boolean;
  close: () => void;
  pathname: string;
  title: string;
}) {
  // Owner decision 17.11.2026: the head uses the assistant too.
  const admin = effectiveRoles(me).some((role) => role === "admin" || role === "head");
  const [section, identity] = pathname.split("/").slice(1);
  const context = useQuery({
    queryKey: [...key, "context", pathname],
    enabled:
      open &&
      admin &&
      !!identity &&
      ["products", "tasks", "tables", "reports"].includes(section),
    queryFn: async ({ signal }) => {
      if (section === "products")
        return (
          await result(
            api.GET("/v3/products/{sku}", {
              params: { path: { sku: identity } },
              signal,
            }),
          )
        ).product.name;
      if (section === "tasks")
        return (
          await result(
            api.GET("/v3/tasks/{identity}", {
              params: { path: { identity } },
              signal,
            }),
          )
        ).title;
      if (section === "tables")
        return (
          await result(
            api.GET("/v3/tables/{identity}", {
              params: { path: { identity } },
              signal,
            }),
          )
        ).name;
      return string(
        object(
          await result(
            api.GET("/v3/reports/{identity}", {
              params: { path: { identity } },
              signal,
            }),
          ),
        ).name,
      );
    },
  });
  const description = `${t.sees}: ${context.data ? `${title.split(" → ")[0]} → ${context.data}` : title}`;
  return admin ? (
    <Chat
      subject={me.id}
      pathname={pathname}
      open={open}
      close={close}
      description={description}
    />
  ) : (
    <SidePanel
      open={open}
      close={close}
      title={t.assistant}
      description={description}
      className="assistant-panel"
      icon={<Sparkles size={20} />}
    >
      <EmptyState title={t.adminOnly} reason={t.adminReason} />
    </SidePanel>
  );
}

function Chat({
  subject,
  pathname,
  open,
  close,
  description,
}: {
  subject: string;
  pathname: string;
  open: boolean;
  close: () => void;
  description: string;
}) {
  const availability = useAIAvailability("system_assistant", t.assistant, open);
  const client = useQueryClient();
  const [selected, setSelected] = useState("");
  const [question, setQuestion] = useState("");
  useEffect(() => {
    const prefill = (event: Event) => {
      const text = (event as CustomEvent<unknown>).detail;
      if (typeof text === "string") setQuestion(text);
    };
    window.addEventListener("platform:block-assistant", prefill);
    return () => window.removeEventListener("platform:block-assistant", prefill);
  }, []);
  const [pending, setPending] = useState<{
    call: string;
    question: string;
    started: number;
  } | null>(() => {
    try {
      const row = object(
        JSON.parse(
          sessionStorage.getItem(`assistant:pending:${subject}`) || "null",
        ),
      );
      return typeof row.call === "string" &&
        typeof row.question === "string" &&
        typeof row.started === "number"
        ? { call: row.call, question: row.question, started: row.started }
        : null;
    } catch {
      return null;
    }
  });
  const [confirm, setConfirm] = useState(false);
  const [completed, setCompleted] = useState<Message | null>(null);
  const retry = useRef<{
    question: string;
    conversation: string;
    id: string;
  } | null>(null);
  const end = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLTextAreaElement>(null);
  useEffect(() => {
    const field = input.current;
    if (!field) return;
    field.style.height = "auto";
    field.style.height = `${Math.min(128, field.scrollHeight)}px`;
  }, [question, open]);
  const status = useQuery({
    queryKey: [...key, "status"],
    enabled: open,
    queryFn: ({ signal }) =>
      result(api.GET("/assistant/status", { signal })).then(object),
    refetchInterval: 60_000,
  });
  const history = useQuery({
    queryKey: [...key, "conversations"],
    enabled: open,
    queryFn: async ({ signal }) =>
      conversations(
        object(await result(api.GET("/assistant/conversations", { signal })))
          .items,
      ),
  });
  const conversation = useQuery({
    queryKey: [...key, selected],
    enabled: open && !!selected,
    queryFn: async ({ signal }) => {
      const data = object(
        await result(
          api.GET("/assistant/conversations/{conversation_id}", {
            params: { path: { conversation_id: selected } },
            signal,
          }),
        ),
      );
      return messages(data.messages);
    },
  });
  const answer = useQuery({
    queryKey: [...key, "answer", pending?.call],
    enabled: !!pending,
    queryFn: ({ signal }) =>
      result(
        api.GET("/assistant/answers/{call_id}", {
          params: { path: { call_id: pending!.call } },
          signal,
        }),
      ).then(object),
    refetchInterval: (query) =>
      !query.state.error && query.state.data?.status === "pending"
        ? 2000
        : false,
  });
  useEffect(() => {
    try {
      if (pending)
        sessionStorage.setItem(
          `assistant:pending:${subject}`,
          JSON.stringify(pending),
        );
      else sessionStorage.removeItem(`assistant:pending:${subject}`);
    } catch {
      /* Chat works even when browser storage is disabled. */
    }
  }, [pending, subject]);
  const settle = (data: Record<string, unknown>) => {
    const id = string(data.conversation_id);
    if (id) setSelected(id);
    setCompleted(messages([data.message])[0] || null);
    setPending(null);
    retry.current = null;
    void client.invalidateQueries({ queryKey: key });
  };
  useEffect(() => {
    if (!pending || !answer.data) return;
    if (answer.data.status === "done") {
      const id = string(answer.data.conversation_id);
      if (id) setSelected(id);
      setCompleted(messages([answer.data.message])[0] || null);
      setPending(null);
      retry.current = null;
      void client.invalidateQueries({ queryKey: key });
    } else if (answer.data.status === "failed") {
      toast.error(string(answer.data.error) || t.askError);
      setPending(null);
      retry.current = null;
    }
  }, [answer.data, pending, client]);
  const ask = useMutation({
    mutationFn: async () => {
      const text = question.trim();
      if (
        retry.current?.question !== text ||
        retry.current.conversation !== selected
      )
        retry.current = {
          question: text,
          conversation: selected,
          id: crypto.randomUUID(),
        };
      return object(
        await result(
          api.POST("/assistant/ask", {
            body: {
              question: text,
              conversation_id: selected || null,
              page: assistantPage(pathname),
              background: true,
              idempotency_key: retry.current.id,
            },
          }),
        ),
      );
    },
    onSuccess: (data) => {
      if (data.status === "pending" && string(data.call_id))
        setPending({
          call: string(data.call_id),
          question: question.trim(),
          started: Date.now(),
        });
      else settle(data);
      setQuestion("");
    },
    onError: () => {
      toast.error(t.askError);
      void status.refetch();
    },
  });
  const remove = useMutation({
    mutationFn: () =>
      result(
        api.DELETE("/assistant/conversations/{conversation_id}", {
          params: { path: { conversation_id: selected } },
        }),
      ),
    onSuccess: () => {
      client.removeQueries({ queryKey: [...key, selected] });
      setSelected("");
      setCompleted(null);
      setConfirm(false);
      void history.refetch();
    },
    onError: () => toast.error(t.deleteError),
  });
  const busy = ask.isPending || !!pending;
  const rows = conversation.data ?? (completed ? [completed] : []);
  useEffect(() => {
    end.current?.scrollIntoView({ block: "nearest" });
  }, [rows.length, pending, ask.isPending]);
  const budget = object(status.data?.budget);
  return (
    <SidePanel
      open={open}
      close={close}
      title={t.assistant}
      description={description}
      className="assistant-panel"
      icon={<Sparkles size={20} />}
      actions={
        <Menu
          trigger={
            <IconButton label={t.conversations}>
              <History size={16} />
            </IconButton>
          }
          items={[
            {
              label: t.newChat,
              disabled: busy,
              action: () => {
                setSelected("");
                setCompleted(null);
                setQuestion("");
              },
            },
            ...(history.data ?? []).map((c) => ({
              id: c.id,
              label: c.title,
              disabled: busy,
              action: () => {
                setSelected(c.id);
                setCompleted(null);
              },
            })),
          ]}
        />
      }
    >
      <div className="assistant-chat">
        <div className="notice-toolbar">
          <Button
            disabled={busy}
            onClick={() => {
              setSelected("");
              setCompleted(null);
              setQuestion("");
            }}
          >
            {t.newChat}
          </Button>
          {selected && (
            <IconButton
              label={t.delete}
              disabled={busy}
              onClick={() => setConfirm(true)}
            >
              <Trash2 size={18} />
            </IconButton>
          )}
        </div>
        {history.isError && (
          <p role="alert">
            {t.error}
            <Button onClick={() => void history.refetch()}>{t.retry}</Button>
          </p>
        )}
        {status.isPending && <Skeleton rows={2} />}
        {status.isError && (
          <div role="alert">
            <p>{t.error}</p>
            <Button onClick={() => void status.refetch()}>{t.retry}</Button>
          </div>
        )}
        {status.data && (
          <div className="small muted assistant-status" role="status">
            {availability.available && status.data.available !== true && (
              <p>
                {t.unavailable}:{" "}
                {(Array.isArray(status.data.problems)
                  ? status.data.problems
                  : []
                )
                  .filter((v): v is string => typeof v === "string")
                  .join(" ")}
              </p>
            )}
            <p>
              {t.budget}: {string(budget.monthly_limit) || t.unlimited} ·{" "}
              {t.spent}: {string(budget.spent) || t.noData} · {t.reserved}:{" "}
              {string(budget.reserved) || t.noData}
            </p>
          </div>
        )}
        <div
          className="assistant-transcript panel-scroll"
          aria-live="polite"
          aria-busy={busy}
        >
          {conversation.isFetching && selected && <Skeleton rows={3} />}
          {conversation.isError && (
            <p role="alert">
              {t.error}
              <Button onClick={() => void conversation.refetch()}>
                {t.retry}
              </Button>
            </p>
          )}
          {!rows.length && !busy && <p className="muted">{t.welcome}</p>}
          {rows.map((message) => (
            <article
              className={`chat-message ${message.role}`}
              key={message.id}
            >
              <Markdown text={message.text} />
              {message.role === "assistant" && (
                <MessageActions
                  message={message}
                  changed={() => void conversation.refetch()}
                />
              )}
            </article>
          ))}
          {pending && (
            <article className="chat-message user">
              <p>{pending.question}</p>
            </article>
          )}
          {busy && (
            <AiProgress
              phase={ask.isPending ? "starting" : "running"}
              since={pending?.started ?? null}
              label={ask.isPending ? t.starting : undefined}
              detail={
                !ask.isPending && Date.now() - (pending?.started ?? 0) > 60_000
                  ? t.delayed
                  : t.waiting
              }
              expected={u22.ai.typical}
            />
          )}
          {pending && answer.isError && (
            <p role="alert">
              {t.noAnswer}
              <Button onClick={() => void answer.refetch()}>{t.retry}</Button>
            </p>
          )}
          <div ref={end} />
        </div>
        <div className="assistant-suggestions" aria-label={t.question}>
          {v6.suggestions.map((text) => (
            <Button
              key={text}
              size="compact"
              disabled={busy}
              onClick={() => setQuestion(text)}
            >
              {text}
            </Button>
          ))}
        </div>
        <AIAvailabilityNotice availability={availability} />
        <form
          onSubmit={(event) => {
            event.preventDefault();
            if (
              !busy &&
              question.trim().length >= 2 &&
              availability.available && status.data?.available === true
            )
              ask.mutate();
          }}
        >
          <label className="field">
            <span>{t.question}</span>
            <textarea
              ref={input}
              aria-label={t.question}
              rows={2}
              maxLength={2000}
              value={question}
              disabled={busy}
              onChange={(event) => setQuestion(event.target.value)}
              onKeyDown={(event) => {
                if (
                  event.key === "Enter" &&
                  !event.shiftKey &&
                  !event.nativeEvent.isComposing
                ) {
                  event.preventDefault();
                  event.currentTarget.form?.requestSubmit();
                }
              }}
            />
          </label>
          <div className="row-between">
            <small className="muted">{t.inputHint}</small>
            <Button
              type="submit"
              variant="primary"
              busy={busy}
              icon={<Send size={16} />}
              disabled={
                busy ||
                question.trim().length < 2 ||
                !availability.available || status.data?.available !== true
              }
            >
              {t.send}
            </Button>
          </div>
        </form>
        <Dialog
          open={confirm}
          onOpenChange={setConfirm}
          title={t.delete}
          description={t.confirmDelete}
        >
          <Button disabled={remove.isPending} onClick={() => setConfirm(false)}>
            {t.cancel}
          </Button>
          <Button
            variant="danger"
            disabled={remove.isPending}
            onClick={() => remove.mutate()}
          >
            {t.confirm}
          </Button>
        </Dialog>
      </div>
    </SidePanel>
  );
}
function MessageActions({
  message,
  changed,
}: {
  message: Message;
  changed: () => void;
}) {
  const rate = useMutation({
    mutationFn: (rating: 1 | -1) =>
      result(
        api.PUT("/assistant/messages/{message_id}/rating", {
          params: { path: { message_id: message.id } },
          body: { rating: message.rating === rating ? null : rating },
        }),
      ),
    onSuccess: changed,
    onError: () => toast.error(t.rateError),
  });
  return (
    <div className="notice-toolbar">
      <IconButton
        label={t.copy}
        onClick={() =>
          void Promise.resolve()
            .then(() => navigator.clipboard.writeText(message.text))
            .then(() => toast.success(t.copied))
            .catch(() => toast.error(t.copyError))
        }
      >
        <Copy size={16} />
      </IconButton>
      <IconButton
        label={t.good}
        aria-pressed={message.rating === 1}
        disabled={rate.isPending}
        onClick={() => rate.mutate(1)}
      >
        <ThumbsUp size={16} />
      </IconButton>
      <IconButton
        label={t.bad}
        aria-pressed={message.rating === -1}
        disabled={rate.isPending}
        onClick={() => rate.mutate(-1)}
      >
        <ThumbsDown size={16} />
      </IconButton>
    </div>
  );
}
