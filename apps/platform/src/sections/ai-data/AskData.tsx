import { AIAvailabilityNotice, useAIAvailability } from "../../ui/AIAvailability";
import "./ask.css";
import { usePhoneLayout } from "../../ui/usePhoneLayout";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import type { Me } from "../../shell/model";
import { Button, Card, Input, Toolbar } from "../../ui/primitives";
import { a9 as t } from "../../i18n/a9";
import { AIState, aiResponse, useAIJob } from "./job";
import { AiProgress } from "../../ui/AiProgress";
import { u22 } from "../../i18n/u22";
import {
  history,
  remember,
  transferAnswer,
  viewerKey,
  type Answer,
} from "./model";
import ReportResult from "../reports/ReportResult";
export default function AskData({
  me,
  go,
  apply,
  compact = false,
}: {
  me: Me;
  go?: (path: string) => void;
  apply?: (answer: Answer) => void;
  compact?: boolean;
}) {
  const phone = usePhoneLayout();
  const owner = viewerKey(me);
  const availability = useAIAvailability("nl_report_query", t.ask);
  const [question, setQuestion] = useState(() =>
    compact ? "" : (new URLSearchParams(location.search).get("ask") ?? ""),
  );
  const [recent, setRecent] = useState(() => history(owner));
  const job = useAIJob<Answer>(
    (value) => value.job.status,
    (value) => value.job.error,
  );
  const answer = job.data;
  const query =
    answer?.job.status === "done" && !answer.problem ? answer.query : null;
  const preview = useQuery({
    queryKey: [
      "platform",
      "reports",
      "ask-preview",
      owner,
      answer?.job.id,
      query,
    ],
    queryFn: ({ signal }) =>
      aiResponse(api.POST("/v3/reports/query", { body: query!, signal })),
    enabled: !!query,
    retry: false,
  });
  const catalog = useQuery({
    queryKey: ["platform", "reports", "catalog", query?.source],
    queryFn: ({ signal }) =>
      aiResponse(
        api.GET("/v3/reports/catalog", {
          params: { query: { source: query?.source ?? "system" } },
          signal,
        }),
      ),
    enabled: !!query,
    retry: false,
  });
  function submit() {
    const text = question.trim();
    if (!text || job.busy || !availability.available) return;
    setRecent(remember(owner, text));
    void job.run(
      (signal) =>
        aiResponse(
          api.POST("/v3/reports/ask", {
            body: { question: text, request_key: crypto.randomUUID() },
            signal,
          }),
        ),
      (data, signal) =>
        aiResponse(
          api.GET("/v3/reports/ask/{job_id}", {
            params: { path: { job_id: data.job.id } },
            signal,
          }),
        ),
    );
  }
  return (
    <Card title={t.ask}>
      <div className="stack a9-ask">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            submit();
          }}
        >
          <Toolbar>
            <Input
              label={t.question}
              placeholder={phone ? t.phonePlaceholder : t.placeholder}
              value={question}
              maxLength={2000}
              required
              onChange={(e) => setQuestion(e.target.value)}
            />
            <Button variant="primary" busy={job.busy} disabled={job.busy || !question.trim() || !availability.available}>
              {t.ask}
            </Button>
          </Toolbar>
        </form>
        <AIAvailabilityNotice availability={availability} />
        <AIState {...job} retry={availability.available ? job.retry : undefined} me={me} />
        {!compact && !!recent.length && (
          <details>
            <summary>{t.history}</summary>
            <div className="stack">
              {recent.map((text) => (
                <Button key={text} onClick={() => setQuestion(text)}>
                  {text}
                </Button>
              ))}
            </div>
          </details>
        )}
        {answer?.job.status === "done" && (
          <div className="stack">
            <strong>{answer.title}</strong>
            {answer.problem ? (
              <p role="alert">{answer.problem}</p>
            ) : (
              <>
                <p>
                  {t.interpretation}: {answer.explanation}
                </p>
                {!!answer.assumptions?.length && (
                  <div>
                    <span>{t.assumptions}</span>
                    <ul>
                      {answer.assumptions.map((item, i) => (
                        <li key={i}>{item}</li>
                      ))}
                    </ul>
                  </div>
                )}
                {preview.isFetching && <AiProgress compact phase="running" label={u22.ai.buildingTable} />}
                <AIState me={me} error={preview.error} />
                {preview.data && catalog.data && (
                  <ReportResult
                    data={preview.data}
                    catalog={catalog.data}
                    kind="table"
                  />
                )}
                {query ? (
                  <Button
                    onClick={() => {
                      if (apply) apply(answer);
                      else {
                        const path = transferAnswer(owner, answer);
                        if (path) go?.(path);
                      }
                    }}
                  >
                    {t.open}
                  </Button>
                ) : (
                  <p>{t.noResult}</p>
                )}
              </>
            )}
          </div>
        )}
      </div>
    </Card>
  );
}
