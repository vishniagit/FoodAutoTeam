import { Choice } from "./Choice";
import { useEffect, useState } from "react";
import {
  useInfiniteQuery,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { api } from "../../api/client";
import { result, type Me, type SearchItem } from "../../shell/model";
import {
  Button,
  Card,
  EmptyState,
  Input,
  Select,
  Toolbar,
} from "../../ui/primitives";
import { Dialog, Tabs } from "../../ui/overlays";
import {
  DateValue,
  Failure,
  State,
  record,
  rows,
  text,
  type Row,
} from "../../ui/Operations";
import { references, teamKey } from "./model";
import { t } from "./copy";

export default function Chats({
  me,
  select,
}: {
  me: Me;
  select: (item: SearchItem) => void;
}) {
  const [mode, setMode] = useState("groups"),
    [chat, setChat] = useState<Row>(),
    [creating, setCreating] = useState(false),
    [object, setObject] = useState<SearchItem>();
  const list = useInfiniteQuery({
    queryKey: [...teamKey, "chats"],
    initialPageParam: 0,
    queryFn: ({ pageParam, signal }) =>
      result(
        api.GET("/v3/team/chats", {
          params: { query: { offset: pageParam } },
          signal,
        }),
      ),
    getNextPageParam: (last, _pages, offset) =>
      last.data.has_more ? offset + 50 : undefined,
  });
  return (
    <>
      <Toolbar>
        <Tabs
          value={mode}
          onChange={setMode}
          items={[
            { value: "groups", label: t.groups },
            { value: "discussions", label: t.discussions },
          ]}
        />
        <span className="grow" />
        {mode === "groups" &&
          me.permissions.includes("tasks.write") &&
          !list.isError && (
            <Button variant="primary" onClick={() => setCreating(true)}>
              {t.newChat}
            </Button>
          )}
      </Toolbar>
      {mode === "groups" ? (
        <>
          <State query={list} />
          <div className="p13b-chat-layout">
            <Card>
              <h2>{t.groups}</h2>
              {list.data?.pages
                .flatMap((page) => rows(page.data.items))
                .map((group) => (
                  <div className="p13b-article" key={text(group.id)}>
                    <Button onClick={() => setChat(group)} variant="ghost">
                      {text(group.title)}
                      {Number(group.unread_count) > 0
                        ? ` · ${text(group.unread_count)}`
                        : ""}
                    </Button>
                  </div>
                ))}
              {list.data && !rows(list.data.pages[0]?.data.items).length && (
                <EmptyState title={t.noChats} reason={t.noChatsReason} />
              )}
              {list.hasNextPage && (
                <Button
                  onClick={() => void list.fetchNextPage()}
                  disabled={list.isFetchingNextPage}
                >
                  {t.more}
                </Button>
              )}
            </Card>
            {chat ? (
              <GroupThread
                key={text(chat.id)}
                id={text(chat.id)}
                select={select}
              />
            ) : (
              <EmptyState title={t.chooseChat} reason={t.noChatsReason} />
            )}
          </div>
        </>
      ) : (
        <>
          <ObjectPicker choose={setObject} />
          {object && (object.kind === "task" || object.kind === "product") && (
            <Discussion
              key={`${object.kind}:${object.id}`}
              object={object as SearchItem & { kind: "task" | "product" }}
              me={me}
              select={select}
            />
          )}
        </>
      )}
      {creating && (
        <CreateChat
          me={me}
          close={() => setCreating(false)}
          created={(group) => {
            setChat(group);
            setCreating(false);
          }}
        />
      )}
    </>
  );
}

function CreateChat({
  me,
  close,
  created,
}: {
  me: Me;
  close: () => void;
  created: (group: Row) => void;
}) {
  const [title, setTitle] = useState(""),
    [members, setMembers] = useState<string[]>([]),
    [requestKey] = useState(() => crypto.randomUUID());
  const people = useQuery({
    queryKey: [...teamKey, "chat-people"],
    queryFn: ({ signal }) => result(api.GET("/v3/team/people", { signal })),
  });
  const client = useQueryClient();
  const mutation = useMutation({
    mutationFn: () =>
      result(
        api.POST("/v3/team/chats", {
          body: { title, member_ids: members, request_key: requestKey },
        }),
      ),
    onSuccess: async (result) => {
      await client.invalidateQueries({ queryKey: teamKey });
      created(result.data);
    },
  });
  return (
    <Dialog
      open
      onOpenChange={(v) => {
        if (!v && !mutation.isPending) close();
      }}
      title={t.newChat}
      description={t.members}
    >
      <form
        className="stack"
        onSubmit={(e) => {
          e.preventDefault();
          mutation.mutate();
        }}
      >
        <Input
          label={t.chatTitle}
          value={title}
          minLength={2}
          maxLength={160}
          required
          onChange={(e) => setTitle(e.target.value)}
        />
        <State query={people} />
        {people.data?.items
          .filter((p) => p.active && p.linked && !p.is_self)
          .map((p) => (
            <Choice
              key={p.id}
              label={p.name}
              checked={members.includes(p.id)}
              onChange={(checked) =>
                setMembers(
                  checked
                    ? [...members, p.id]
                    : members.filter((id) => id !== p.id),
                )
              }
            />
          ))}
        <Failure error={mutation.error} />
        <Button
          disabled={
            mutation.isPending ||
            !people.data ||
            !me.permissions.includes("tasks.write")
          }
        >
          {t.create}
        </Button>
      </form>
    </Dialog>
  );
}

function GroupThread({
  id,
  select,
}: {
  id: string;
  select: (item: SearchItem) => void;
}) {
  const group = useQuery({
    queryKey: [...teamKey, "chat", id],
    queryFn: ({ signal }) =>
      result(
        api.GET("/v3/team/chats/{identity}", {
          params: { path: { identity: id } },
          signal,
        }),
      ),
  });
  const history = useInfiniteQuery({
    queryKey: [...teamKey, "messages", id],
    initialPageParam: undefined as number | undefined,
    queryFn: ({ pageParam, signal }) =>
      result(
        api.GET("/v3/team/chats/{identity}/messages", {
          params: { path: { identity: id }, query: { before_seq: pageParam } },
          signal,
        }),
      ),
    getNextPageParam: (last) =>
      last.data.has_more ? Number(last.data.before_seq) : undefined,
  });
  const [reply, setReply] = useState<Row>();
  const messages =
    history.data?.pages
      .slice()
      .reverse()
      .flatMap((page) => rows(page.data.items)) ?? [];
  return (
    <Card>
      <h2>{text(group.data?.data.title, t.groups)}</h2>
      <State query={group} />
      <State query={history} />
      {history.hasNextPage && (
        <Button
          onClick={() => void history.fetchNextPage()}
          disabled={history.isFetchingNextPage}
        >
          {t.older}
        </Button>
      )}
      <div
        role="log"
        aria-label={t.groups}
        aria-live="polite"
        className="p13b-thread"
      >
        {messages.map((message) => (
          <div className="p13b-message" key={text(message.id)}>
            <strong>{text(message.author)}</strong>
            <small className="muted">
              {" "}
              · <DateValue value={message.created_at} time />
            </small>
            {!!message.reply && (
              <blockquote>
                {text(record(message.reply).author)}:{" "}
                {text(record(message.reply).text)}
              </blockquote>
            )}
            <MessageText value={text(message.text, "")} select={select} />
            {!!group.data?.data.can_send && !message.deleted && (
              <Button variant="ghost" onClick={() => setReply(message)}>
                {t.reply}
              </Button>
            )}
          </div>
        ))}
        {history.data && !messages.length && (
          <p className="muted">{t.noMessages}</p>
        )}
      </div>
      {group.data?.data.can_send ? (
        <Composer
          key={id}
          chatId={id}
          reply={reply}
          cancelReply={() => setReply(undefined)}
          people={rows(group.data.data.members)}
        />
      ) : (
        group.data && <p className="muted">{t.readOnly}</p>
      )}
    </Card>
  );
}

function Discussion({
  object,
  me,
  select,
}: {
  object: SearchItem & { kind: "task" | "product" };
  me: Me;
  select: (item: SearchItem) => void;
}) {
  const query = useInfiniteQuery({
    queryKey: [...teamKey, "discussion", object.kind, object.id],
    initialPageParam: undefined as string | undefined,
    queryFn: ({ pageParam, signal }) =>
      result(
        api.GET("/v3/team/discussions/{kind}/{identity}", {
          params: {
            path: { kind: object.kind, identity: object.id },
            query: { before: pageParam },
          },
          signal,
        }),
      ),
    getNextPageParam: (last) =>
      last.data.has_more ? text(last.data.next_before) : undefined,
  });
  const people = useQuery({
    queryKey: [...teamKey, "discussion-people"],
    queryFn: ({ signal }) => result(api.GET("/v3/team/people", { signal })),
  });
  return (
    <Card>
      <h2>{object.title}</h2>
      <Button variant="ghost" onClick={() => select(object)}>
        {t.object}
      </Button>
      <State query={query} />
      {query.hasNextPage && (
        <Button
          onClick={() => void query.fetchNextPage()}
          disabled={query.isFetchingNextPage}
        >
          {t.older}
        </Button>
      )}
      <div
        role="log"
        aria-label={t.discussions}
        aria-live="polite"
        className="p13b-thread"
      >
        {query.data &&
          query.data.pages.every((p) => rows(p.data.items).length === 0) && (
            <p className="muted">{t.noMessages}</p>
          )}
        {query.data?.pages
          .slice()
          .reverse()
          .flatMap((p) => rows(p.data.items))
          .map((m) => (
            <div key={text(m.id)} className="p13b-message">
              <strong>{text(m.actor_label)}</strong>
              <small>
                {" "}
                · <DateValue value={m.created_at} time />
              </small>
              <MessageText value={text(m.text)} select={select} />
            </div>
          ))}
      </div>
      {me.permissions.includes("tasks.write") && query.data && (
        <Composer
          discussion={object}
          people={(people.data?.items ?? [])
            .filter((p) => p.active)
            .map((p) => ({ id: p.id, name: p.name }))}
          cancelReply={() => {}}
        />
      )}
    </Card>
  );
}

function Composer({
  chatId,
  discussion,
  reply,
  cancelReply,
  people,
}: {
  chatId?: string;
  discussion?: SearchItem & { kind: "task" | "product" };
  reply?: Row;
  cancelReply: () => void;
  people: Row[];
}) {
  const [value, setValue] = useState(""),
    [request, setRequest] = useState(() => ({
      key: crypto.randomUUID(),
      body: "",
    })),
    [linking, setLinking] = useState(false);
  const client = useQueryClient();
  const mutation = useMutation({
    mutationFn: ({ key, body }: { key: string; body: string }) =>
      discussion
        ? result(
            api.POST("/v3/team/discussions/{kind}/{identity}", {
              params: {
                path: { kind: discussion.kind, identity: discussion.id },
              },
              body: { text: body, request_id: key },
            }),
          )
        : result(
            api.POST("/v3/team/chats/{identity}/messages", {
              params: { path: { identity: chatId! } },
              body: {
                text: body,
                request_key: key,
                reply_to_id: reply ? text(reply.id) : null,
              },
            }),
          ),
    onSuccess: async () => {
      setValue("");
      setRequest({ key: crypto.randomUUID(), body: "" });
      cancelReply();
      await client.invalidateQueries({ queryKey: teamKey });
    },
  });
  return (
    <form
      className="stack"
      onSubmit={(e) => {
        e.preventDefault();
        const next =
          request.body === value
            ? request
            : { key: crypto.randomUUID(), body: value };
        setRequest(next);
        mutation.mutate(next);
      }}
    >
      {reply && (
        <div className="row-between">
          <span>
            {t.replying}: {text(reply.author)} ·{" "}
            {text(reply.text).slice(0, 120)}
          </span>
          <Button type="button" onClick={cancelReply}>
            {t.cancel}
          </Button>
        </div>
      )}
      <label className="field">
        <span>{t.message}</span>
        <textarea
          aria-label={t.message}
          required
          maxLength={4000}
          value={value}
          disabled={mutation.isPending}
          onChange={(e) => setValue(e.target.value)}
        />
      </label>
      <Toolbar>
        <Select
          label={t.mention}
          value="none"
          options={[
            { value: "none", label: t.mention },
            ...people.map((p) => ({ value: text(p.id), label: text(p.name) })),
          ]}
          onChange={(id) => {
            if (mutation.isPending) return;
            const p = people.find((p) => p.id === id);
            if (p) setValue(`${value} @[${text(p.name)}](employee:${id}) `);
          }}
        />
        <Button
          type="button"
          disabled={mutation.isPending}
          onClick={() => setLinking((v) => !v)}
        >
          {t.link}
        </Button>
        <Button
          variant="primary"
          disabled={mutation.isPending || !value.trim() || value.length > 4000}
        >
          {t.send}
        </Button>
      </Toolbar>
      {linking && (
        <ObjectPicker
          choose={(object) => {
            setValue(
              `${value} [${object.title.replace(/[\]\n]/g, " ")}](${object.kind === "task" ? "/tasks/" : "/products/"}${object.id}) `,
            );
            setLinking(false);
          }}
        />
      )}
      <Failure error={mutation.error} />
    </form>
  );
}

function ObjectPicker({ choose }: { choose: (item: SearchItem) => void }) {
  const [q, setQ] = useState(""),
    [term, setTerm] = useState("");
  useEffect(() => {
    const timer = setTimeout(() => setTerm(q.trim()), 180);
    return () => clearTimeout(timer);
  }, [q]);
  const query = useQuery({
    queryKey: ["platform", "search", term],
    queryFn: ({ signal }) =>
      result(api.GET("/v3/search", { params: { query: { q: term } }, signal })),
    enabled: !!term,
  });
  return (
    <div className="stack">
      <Input
        label={t.objectSearch}
        value={q}
        onChange={(e) => setQ(e.target.value)}
      />
      <Failure error={query.error} />
      {query.data?.items
        .filter((i) => i.kind === "task" || i.kind === "product")
        .map((item) => (
          <Button
            key={`${item.kind}:${item.id}`}
            type="button"
            variant="ghost"
            onClick={() => choose(item)}
          >
            {item.title}
          </Button>
        ))}
    </div>
  );
}

function MessageText({
  value,
  select,
}: {
  value: string;
  select: (item: SearchItem) => void;
}) {
  const refs = references(value);
  let offset = 0;
  return (
    <p className="p13b-text">
      {refs.map((ref) => {
        const prefix = value.slice(offset, ref.index);
        offset = ref.index + ref.raw.length;
        return (
          <span key={ref.index}>
            {prefix}
            {ref.kind === "employee" ? (
              <strong>@{ref.label}</strong>
            ) : (
              <Button
                type="button"
                variant="ghost"
                onClick={() =>
                  select({
                    kind: ref.kind === "task" ? "task" : "product",
                    id: ref.id,
                    title: ref.label,
                  })
                }
              >
                {ref.label}
              </Button>
            )}
          </span>
        );
      })}
      {value.slice(offset)}
    </p>
  );
}
