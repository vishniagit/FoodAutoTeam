import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import type { components } from "../../api/schema";
import { result } from "../../shell/model";
import { Button, Card, Checkbox, Input } from "../../ui/primitives";
import { State } from "../../ui/Operations";
import { taskResult } from "../tasks/t15-api";
import { t15 as t } from "../tasks/t15-copy";
import "../tasks/t15.css";
type Settings = components["schemas"]["TaskTelegramSettings"];
export default function TaskTelegram() {
  const query = useQuery({
    queryKey: ["platform", "task-telegram"],
    queryFn: () => result(api.GET("/v3/settings/task-telegram")),
  });
  return (
    <Card title={t.notifications}>
      <State query={query} />
      {query.data && (
        <Form
          key={`${query.data.version}-${query.data.global_version}-${query.data.linked}`}
          data={query.data}
          refresh={() => void query.refetch()}
        />
      )}
    </Card>
  );
}
function Form({ data, refresh }: { data: Settings; refresh: () => void }) {
  const [digest, setDigest] = useState(data.digest_enabled ?? false),
    [mentions, setMentions] = useState(data.mentions_enabled ?? true),
    [global, setGlobal] = useState(data.global_enabled ?? false),
    [minute, setMinute] = useState(data.daily_minute ?? 540),
    [command, setCommand] = useState("");
  const mutation = useMutation({
    mutationFn: (run: () => Promise<unknown>) => run(),
    onSuccess: refresh,
  });
  return (
    <div className="stack">
      <p>{data.linked ? t.linked : t.unlinked}</p>
      <p className="muted">{t.holidays}</p>
      {!data.link_ready && <p className="muted">{t.offline}</p>}
      {data.can_admin && (
        <Checkbox
          label={t.global}
          showLabel
          checked={global}
          onChange={setGlobal}
        />
      )}
      <Checkbox
        label={t.digest}
        showLabel
        checked={digest}
        onChange={setDigest}
      />
      <Checkbox
        label={t.mentions}
        showLabel
        checked={mentions}
        onChange={setMentions}
      />
      <Input
        label={t.time}
        type="time"
        value={`${String(Math.floor(minute / 60)).padStart(2, "0")}:${String(minute % 60).padStart(2, "0")}`}
        onChange={(e) => {
          const [h, m] = e.target.value.split(":").map(Number);
          if (Number.isFinite(h + m)) setMinute(h * 60 + m);
        }}
      />
      {mutation.error && <p role="alert">{mutation.error.message}</p>}
      <div className="row t15-wrap">
        <Button
          disabled={mutation.isPending}
          onClick={() =>
            mutation.mutate(() =>
              taskResult(
                api.PUT("/v3/settings/task-telegram", {
                  body: {
                    version: data.version,
                    global_version: data.global_version,
                    digest_enabled: digest,
                    mentions_enabled: mentions,
                    daily_minute: minute,
                    ...(data.can_admin
                      ? {
                          global_enabled: global,
                          global_version: data.global_version,
                        }
                      : {}),
                  },
                }),
              ),
            )
          }
        >
          {t.save}
        </Button>
        <Button
          disabled={mutation.isPending || !data.link_ready}
          onClick={() =>
            mutation.mutate(async () => {
              const result = await taskResult(
                api.POST("/v3/settings/task-telegram/link"),
              );
              setCommand(result.command);
            })
          }
        >
          {t.link}
        </Button>
        {data.linked && (
          <Button
            disabled={mutation.isPending}
            onClick={() =>
              mutation.mutate(async () => {
                const { response } = await api.DELETE(
                  "/v3/settings/task-telegram/link",
                );
                if (!response.ok) throw new Error(t.failed);
              })
            }
          >
            {t.revoke}
          </Button>
        )}
      </div>
      {command && (
        <div>
          <p>{t.linkHint}</p>
          <code className="t15-command">{command}</code>
        </div>
      )}
      <details>
        <summary>{t.preview}</summary>
        <pre className="t15-digest-preview">
          {data.preview
            .replace(/<[^>]+>/g, "")
            .replaceAll("&amp;", "&")
            .replaceAll("&lt;", "<")
            .replaceAll("&gt;", ">")}
        </pre>
      </details>
    </div>
  );
}
