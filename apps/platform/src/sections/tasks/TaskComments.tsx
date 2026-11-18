import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../api/client";
import { result } from "../../shell/model";
import { Button } from "../../ui/primitives";
import { State } from "../../ui/Operations";
import { date } from "../../lib/format";
import { p3 } from "../../i18n/p3";
import { t15 as t } from "./t15-copy";
import { taskResult } from "./t15-api";
import { tasksKey } from "./queries";
import type { TaskDetail } from "./model";
export function TaskComments({ task }: { task: TaskDetail }) {
  const [edit, setEdit] = useState<string>(),
    [value, setValue] = useState(""),
    [mentions, setMentions] = useState<string[]>([]);
  const client = useQueryClient();
  const people = useQuery({
    queryKey: [...tasksKey, "mentions", task.id],
    queryFn: () =>
      result(
        api.GET("/v3/tasks/{identity}/mention-people", {
          params: { path: { identity: task.id } },
        }),
      ),
  });
  const mutation = useMutation({
    mutationFn: () => {
      const body = {
        version: task.version,
        text: value.trim(),
        mention_ids: mentions.filter((id) => {
          const person = people.data?.items.find((p) => p.id === id);
          return person && value.includes("@" + person.name);
        }),
      };
      return edit
        ? taskResult(
            api.PATCH("/v3/tasks/{identity}/comments/{comment_id}", {
              params: { path: { identity: task.id, comment_id: edit } },
              body,
            }),
          )
        : taskResult(
            api.POST("/v3/tasks/{identity}/comments", {
              params: { path: { identity: task.id } },
              body,
            }),
          );
    },
    onSuccess: () => {
      setEdit(undefined);
      setValue("");
      setMentions([]);
    },
    onSettled: () => client.invalidateQueries({ queryKey: tasksKey }),
  });
  const match = /(?:^|\s)@([^@\s]*)$/u.exec(value),
    needle = match?.[1].toLocaleLowerCase("ru");
  return (
    <>
      <h3>{p3.comments}</h3>
      <ul className="p3-timeline" aria-label={p3.comments}>
        {task.comments.map((row) => (
          <li key={row.id}>
            <small className="muted">
              {date(row.at)} · {row.author}
            </small>
            <p className="p3-description">{row.text}</p>
            {row.can_edit && (
              <Button
                variant="ghost"
                onClick={() => {
                  setEdit(row.id);
                  setValue(row.text);
                  setMentions(row.mention_ids ?? []);
                }}
              >
                {t.editComment}
              </Button>
            )}
          </li>
        ))}
      </ul>
      {!task.comments.length && <p className="muted">{p3.noComments}</p>}
      {task.can_update && (
        <form
          className="stack"
          onSubmit={(e) => {
            e.preventDefault();
            if (value.trim()) mutation.mutate();
          }}
        >
          <label className="field-label">
            {p3.comment}
            <textarea
              aria-label={p3.comment}
              className="input"
              value={value}
              maxLength={4000}
              required
              onChange={(e) => setValue(e.target.value)}
            />
          </label>
          <small className="muted">{t.mentionHint}</small>
          {needle !== undefined && (
            <>
              <State query={people} />
              <ul className="t15-options" aria-label={t.mentions}>
                {(people.data?.items ?? [])
                  .filter((p) =>
                    p.name.toLocaleLowerCase("ru").includes(needle),
                  )
                  .map((person) => (
                    <li key={person.id}>
                      <Button
                        disabled={!person.can_mention}
                        onClick={() => {
                          setValue(
                            value.slice(0, value.lastIndexOf("@")) +
                              "@" +
                              person.name +
                              " ",
                          );
                          setMentions([...new Set([...mentions, person.id])]);
                        }}
                      >
                        {person.name}
                      </Button>
                      {!person.can_mention && <small>{t.noAccess}</small>}
                    </li>
                  ))}
              </ul>
            </>
          )}
          {mutation.error && <p role="alert">{mutation.error.message}</p>}
          <div className="row">
            <Button
              type="submit"
              disabled={!value.trim() || mutation.isPending}
            >
              {edit ? t.save : p3.send}
            </Button>
            {edit && (
              <Button
                onClick={() => {
                  setEdit(undefined);
                  setValue("");
                  setMentions([]);
                }}
              >
                {t.cancel}
              </Button>
            )}
          </div>
        </form>
      )}
    </>
  );
}
