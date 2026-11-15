import { useState } from "react";
import {
  useInfiniteQuery,
  useMutation,
  useQueryClient,
} from "@tanstack/react-query";
import { api } from "../api/client";
import { result } from "../shell/model";
import { Button } from "./primitives";
import { Failure, State, rows, text, DateValue } from "./Operations";
import Attachments from "./Attachments";
import { p22 as t } from "../i18n/p22";
export default function ApprovalComments({
  id,
  canWrite,
}: {
  id: string;
  canWrite: boolean;
}) {
  const client = useQueryClient(),
    key = ["platform", "approval-comments", id],
    [value, setValue] = useState(""),
    [requestId, setRequestId] = useState(() => crypto.randomUUID());
  const query = useInfiniteQuery({
    queryKey: key,
    initialPageParam: undefined as string | undefined,
    queryFn: ({ pageParam, signal }) =>
      result(
        api.GET("/v3/team/discussions/{kind}/{identity}", {
          params: {
            path: { kind: "approval", identity: id },
            query: { before: pageParam },
          },
          signal,
        }),
      ),
    getNextPageParam: (last) =>
      last.data.has_more ? text(last.data.next_before) : undefined,
  });
  const mutation = useMutation({
    mutationFn: () =>
      result(
        api.POST("/v3/team/discussions/{kind}/{identity}", {
          params: { path: { kind: "approval", identity: id } },
          body: { text: value, request_id: requestId },
        }),
      ),
    onSuccess: async () => {
      setValue("");
      setRequestId(crypto.randomUUID());
      await client.invalidateQueries({ queryKey: key });
    },
  });
  return (
    <div className="stack">
      <State query={query} />
      {query.hasNextPage && (
        <Button onClick={() => void query.fetchNextPage()}>{t.previous}</Button>
      )}
      {query.data?.pages
        .slice()
        .reverse()
        .flatMap((p) => rows(p.data.items))
        .map((message) => (
          <article className="stack" key={text(message.id)}>
            <strong>{text(message.actor_label)}</strong>
            <DateValue value={message.created_at} time />
            <p>{text(message.text)}</p>
            <Attachments
              objectType="discussion_message"
              objectId={text(message.id)}
            />
          </article>
        ))}
      {canWrite && (
        <form
          className="stack"
          onSubmit={(e) => {
            e.preventDefault();
            mutation.mutate();
          }}
        >
          <label className="field">
            <span>{t.notes}</span>
            <textarea
              required
              maxLength={4000}
              value={value}
              disabled={mutation.isPending}
              onChange={(e) => {
                setValue(e.target.value);
                setRequestId(crypto.randomUUID());
              }}
            />
          </label>
          <Failure error={mutation.error} />
          <Button disabled={mutation.isPending || !value.trim()}>
            {t.send}
          </Button>
        </form>
      )}
    </div>
  );
}
