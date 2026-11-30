import { TrialCandidates } from "./TrialCandidates";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api } from "../../api/client";
import { result } from "../../shell/model";
import { money } from "../../lib/format";
import { oneDecimal } from "../sales/PriceRules";
import { Button, EmptyState } from "../../ui/primitives";
import { Dialog } from "../../ui/overlays";
import { Failure, Missing, State, record } from "../../ui/Operations";
import { t } from "./copy";
import { queryKey, type Rule } from "./model";

export function Snapshot({ value }: { value: unknown }) {
  if (value == null) return <Missing />;
  const fields = Object.entries(record(value)).filter(([key]) =>
    Object.hasOwn(t.fields, key),
  );
  return fields.length ? (
    <dl className="autopilot-snapshot">
      {fields.map(([key, entry]) => (
        <div key={key}>
          <dt>{t.fields[key as keyof typeof t.fields]}</dt>
          <dd>
            {entry == null ? t.missing
              : ["price", "seller_price", "buyer_price", "action_price"].includes(key)
                ? money(Number(entry))
                : key === "discount" || key === "margin_pct"
                  ? `${oneDecimal(String(entry))}\u00a0%`
                  : key === "joined" ? entry ? t.joined : t.notJoined
                    : typeof entry === "string" || typeof entry === "number" ? String(entry) : t.missing}
          </dd>
        </div>
      ))}
    </dl>
  ) : (
    <pre className="autopilot-snapshot">{JSON.stringify(value, null, 2)}</pre>
  );
}

export function RuleTrial({
  rule,
  canCreate,
  close,
  created,
}: {
  rule: Rule;
  canCreate: boolean;
  close: () => void;
  created: () => void;
}) {
  const client = useQueryClient(),
    [cursor, setCursor] = useState("");
  const trial = useQuery({
    queryKey: [...queryKey, "trial", rule.id, rule.version, cursor],
    queryFn: () =>
      result(
        api.POST("/v3/autopilot/rules/{identity}/trial", {
          params: { path: { identity: rule.id } },
          body: { version: rule.version, cursor },
        }),
      ),
    staleTime: 0,
  });
  const save = useMutation({
    mutationFn: () =>
      result(
        api.POST("/v3/autopilot/rules/{identity}/drafts", {
          params: { path: { identity: rule.id } },
          body: {
            version: rule.version,
            cursor,
            preview_hash: trial.data!.preview_hash,
          },
        }),
      ),
    onSuccess: async (value) => {
      await Promise.all([
        client.invalidateQueries({ queryKey }),
        client.invalidateQueries({ queryKey: ["platform", "actions"] }),
        client.invalidateQueries({ queryKey: ["platform", "ads-search"] }),
        client.invalidateQueries({ queryKey: ["platform", "myday"] }),
      ]);
      toast.success(
        `${t.generated}: ${value.items.length} ${t.drafts}, ${value.tasks_created} ${t.tasks}`,
      );
      created();
    },
  });
  return (
    <Dialog
      open
      onOpenChange={(open) => {
        if (!open && !save.isPending) close();
      }}
      title={t.trial}
      description={t.trialHint}
    >
      <h3>{rule.name}</h3>
      <State query={trial} />
      {trial.data &&
        (trial.data.items.length ? (
          <TrialCandidates items={trial.data.items} />
        ) : (
          <EmptyState title={t.noTrial} reason={t.noTrialReason} />
        ))}
      <Failure error={save.error} />
      <div className="autopilot-actions">
        <Button onClick={() => void trial.refetch()} disabled={save.isPending}>
          {t.refresh}
        </Button>
        {trial.data?.next_cursor && (
          <Button
            disabled={save.isPending}
            onClick={() => setCursor(trial.data!.next_cursor)}
          >
            {t.next}
          </Button>
        )}
        {canCreate && (
          <Button
            variant="primary"
            disabled={
              save.isPending ||
              trial.isFetching ||
              !rule.enabled ||
              !trial.data?.items.some((item) => item.eligible)
            }
            onClick={() => save.mutate()}
          >
            {rule.kind === "stock_low" || rule.kind === "content"
              ? t.createTasks
              : t.createDrafts}
          </Button>
        )}
      </div>
    </Dialog>
  );
}
