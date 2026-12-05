import { TableRows } from "../../ui/TableRows";
import { Toolbar, MarketplaceTag } from "../../ui/primitives";
import { ContextTableRow } from "../../ui/ContextTableRow";
import { system } from "../../i18n/system";
import { useState } from "react";
import { objectActions } from "../../ui/ContextMenu";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api } from "../../api/client";
import { ApiError, result } from "../../shell/model";
import { QueryState } from "../../shell/Screens";
import { Badge, Button, Card } from "../../ui/primitives";
import { Dialog } from "../../ui/overlays";
import { date } from "../../lib/format";
import { f } from "./copy";
import { marketName, statusName, type Created, type Item } from "./model";

export function ActionPreview({
  created,
  liveWrites,
  open,
  close,
  canConfirm,
}: {
  created: Created;
  liveWrites?: boolean;
  open: boolean;
  close: () => void;
  canConfirm: boolean;
}) {
  const client = useQueryClient();
  const [confirmed, setConfirmed] = useState(false);
  const [cancelled, setCancelled] = useState(false);
  const mutation = useMutation({
    mutationFn: async (cancel: boolean) => {
      if (cancel) {
        for (const a of created.items)
          await result(
            api.POST("/v3/actions/{identity}/cancel", {
              params: { path: { identity: a.id } },
              body: { version: a.version },
            }),
          );
        setCancelled(true);
      } else {
        if (created.batch_id)
          await result(
            api.POST("/v3/actions/batches/{batch_id}/confirm", {
              params: { path: { batch_id: created.batch_id } },
              body: {
                versions: Object.fromEntries(
                  created.items.map((a) => [a.id, a.version]),
                ),
              },
            }),
          );
        else {
          const a = created.items[0];
          await result(
            api.POST("/v3/actions/{identity}/confirm", {
              params: { path: { identity: a.id } },
              body: { version: a.version },
            }),
          );
        }
        setConfirmed(true);
      }
      await client.invalidateQueries({
        queryKey: ["platform", "feedback", "actions"],
      });
    },
    onError: (e) =>
      toast.error(
        e instanceof ApiError && e.status === 409 ? f.conflict : f.failed,
      ),
  });
  return (
    <Dialog
      open={open}
      onOpenChange={(v) => {
        if (!v) close();
      }}
      title={created.batch_id ? f.previewBatch : f.preview}
      description={f.previewHint}
    >
      <div
        className="stack p11-preview"
        tabIndex={0}
        role="region"
        aria-label={f.preview}
      >
        {created.items.map((a) => (
          <Card key={a.id} title={`${marketName(a.provider)} · ${a.kind === "question_answer" ? f.question : f.review}`}
          >
            <dl>
              <dt>{f.before}</dt>
              <dd>
                {String(
                  (a.payload.before as { text?: string } | undefined)?.text ||
                    f.noAnswer,
                )}
              </dd>
              <dt>{f.after}</dt>
              <dd>{String(a.payload.text ?? f.noData)}</dd>
            </dl>
            <p>{liveWrites === false || a.preview.live_execution === false ? f.notPublished
              : a.preview.live_execution === true ? f.publishedAfterCheck : f.waitForMode}</p>
          </Card>
        ))}
      </div>
      {mutation.error && <p role="alert">{f.conflict}</p>}
      {confirmed ? (
        <p role="status">{f.statuses.confirmed}</p>
      ) : cancelled ? (
        <p role="status">{f.statuses.cancelled}</p>
      ) : (
        <Toolbar>
          <Button
            disabled={!canConfirm || mutation.isPending || !created.items.length
              || (liveWrites !== false && created.items.some(a => typeof a.preview.live_execution !== "boolean"))}
            title={!canConfirm ? f.needConfirmation : undefined}
            onClick={() => mutation.mutate(false)}
          >
            {created.batch_id ? f.confirmBatch : f.confirm}
          </Button>
          {created.items.length > 0 && created.items.every(row => row.can_cancel === true) && <Button
            variant="ghost"
            disabled={mutation.isPending}
            onClick={() => mutation.mutate(true)}
          >
            {f.cancel}
          </Button>}
        </Toolbar>
      )}
    </Dialog>
  );
}

export function Actions({ preview,
  feedback,
}: { preview: (created: Created) => void; feedback: Item[];
}) {
  const resume = useMutation({
    mutationFn: async (action: Created["items"][number]) => {
      if (action.batch_id) {
        const page = await result(
          api.GET("/v3/actions", {
            params: { query: { batch_id: action.batch_id, limit: 100 } },
          }),
        );
        preview({ items: page.items, batch_id: action.batch_id });
      } else
        preview({
          items: [
            await result(
              api.GET("/v3/actions/{identity}", {
                params: { path: { identity: action.id } },
              }),
            ),
          ],
          batch_id: null,
        });
    },
    onError: () => toast.error(f.failed),
  });
  const actions = useQuery({
    queryKey: ["platform", "feedback", "actions"],
    queryFn: async () => {
      const pages = await Promise.all(
        ["review_reply", "question_answer"].map((kind) =>
          result(
            api.GET("/v3/actions", {
              params: {
                query: {
                  kind: kind as "review_reply" | "question_answer",
                  limit: 20,
                },
              },
            }),
          ),
        ),
      );
      return pages
        .flatMap((p) => p.items)
        .sort((a, b) => b.created_at.localeCompare(a.created_at));
    },
    refetchInterval: (q) =>
      q.state.data?.some((a) => ["confirmed", "running"].includes(a.status))
        ? 2000
        : false,
  });
  return (
    <Card
      title={f.actionJournal}
      aside={
        <Button variant="ghost" onClick={() => void actions.refetch()}>
          {f.refreshActions}
        </Button>
      }
    >
      <QueryState query={actions} />
      {actions.data ? (() => {
          const headings = [
              f.actionProduct,
              f.market,
              f.status,
              f.date,
              system.actions,
            ];
            const rows = actions.data.map((a) => {
            const item = feedback.find(
                (item) => item.provider === a.provider && item.source_id === a.subject,
              );
              const name = item?.name || (a.kind === "question_answer" ? f.question : f.review);
            return (
                <ContextTableRow key={a.id} label={name}
                  actions={objectActions({
                    open:
                      a.status === "draft" ? () => resume.mutate(a) : undefined,
                  })}
                >
                  <td>
                    {item?.sku_id ? (
                      <a href={`/products/${encodeURIComponent(item.sku_id)}`}>
                        {name}
                      </a>
                    ) : (
                      name
                    )}
                  </td>
                  <td>
                    <MarketplaceTag market={a.provider} />
                  </td>
                  <td>
                    <Badge
                      tone={
                        a.status === "failed" || a.status === "verify_failed" ? "danger" : a.status === "done" || a.status === "dry_run_ok" ? "success" : "neutral"
                      }
                    >
                      {a.status === "dry_run_ok" ? f.dryRun : statusName(a.status)}
                    </Badge>
                    {a.error && <small>{a.error}</small>}
                  </td>
                  <td>{date(a.created_at)}</td>
                </ContextTableRow>
              );
            });
          return (
              <TableRows emptyState={<p className="muted">{f.noData}</p>} tableId="feedback.action-journal" caption={f.actionJournal}
                headings={headings}
              >
                {rows}
              </TableRows>
            );
          })() : !actions.isPending && <p className="muted">{f.noData}</p>}
    </Card>
  );
}
