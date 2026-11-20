import { effectiveRoles } from "../../shell/model";
import { decisionResult, DecisionError } from "../autopilot/decision-result";
import DecisionPreview from "../autopilot/DecisionPreview";
import { decisionName } from "../autopilot/decision-preview";
import { f3 } from "../autopilot/f3-copy";
import { MarketplaceTag } from "../../ui/primitives";
import ApprovalComments from "../../ui/ApprovalComments";
import { p22 } from "../../i18n/p22";
import {
  ContextMenu,
  ContextMenuButton,
  objectActions,
} from "../../ui/ContextMenu";
import { useState } from "react";
import {
  useInfiniteQuery,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { toast } from "sonner";
import { api } from "../../api/client";
import { ApiError, result, type Me } from "../../shell/model";
import { QueryState } from "../../shell/Screens";
import { p3 as t } from "../../i18n/p3";
import { Badge, Button, Card, RowActions } from "../../ui/primitives";
import { DrillLink } from "../../experience/Navigation";
import { Dialog } from "../../ui/overlays";
import type { Day } from "./model";
export default function Actions({
  me,
  decisions,
}: {
  me: Me;
  decisions: Day["decisions"];
}) {
  const [id, setId] = useState<string | null>(() =>
    new URLSearchParams(location.hash.slice(1)).get("action"),
  );
  const [reason, setReason] = useState("");
  const [approvalId, setApprovalId] = useState<string>();
  const [open, setOpen] = useState(!!id);
  const client = useQueryClient();
  const canRead = me.permissions.includes("mp_actions.read");
  const canConfirm =
    me.permissions.includes("mp_actions.write") &&
    effectiveRoles(me).some((role) =>
      ["head", "admin", "marketplace_manager"].includes(role),
    );
  const drafts = useInfiniteQuery({
    queryKey: ["platform", "actions", "draft"],
    enabled: canRead,
    initialPageParam: undefined as string | undefined,
    queryFn: ({ pageParam }) =>
      result(
        api.GET("/v3/actions", {
          params: { query: { status: "draft", cursor: pageParam, limit: 100 } },
        }),
      ),
    getNextPageParam: (last) => last.next_cursor || undefined,
  });
  const detail = useQuery({
    queryKey: ["platform", "actions", "detail", id],
    enabled: canRead && !!id && open,
    queryFn: () =>
      result(
        api.GET("/v3/actions/{identity}", {
          params: { path: { identity: id! } },
        }),
      ),
    refetchInterval: (query) =>
      ["confirmed", "running"].includes(query.state.data?.status || "")
        ? 1000
        : false,
  });
  const confirm = useMutation({
    mutationFn: () =>
      decisionResult(
        api.POST("/v3/actions/{identity}/confirm", {
          params: { path: { identity: id! } },
          body: { version: detail.data!.version, reason },
        }),
      ),
    onSuccess: (data) => {
      client.setQueryData(["platform", "actions", "detail", data.id], data);
    },
    onError: (error) =>
      toast.error(
        error instanceof DecisionError
          ? error.message
          : error instanceof ApiError && error.status === 409
            ? t.conflict
            : t.failed,
      ),
    onSettled: () => {
      void client.invalidateQueries({ queryKey: ["platform", "actions"] });
      void client.invalidateQueries({ queryKey: ["platform", "myday"] });
    },
  });
  const action = detail.data;
  const factory = action?.payload.factory as {sku_id?: string; form?: {category_id?: string}} | undefined;
  const category = useQuery({queryKey:["platform","factory","category",action?.provider,factory?.form?.category_id], enabled:!!factory?.form?.category_id,
    queryFn:()=>result(api.GET("/v3/factory/categories/{category_id}",{params:{path:{category_id:factory!.form!.category_id!},query:{provider:action!.provider}}})),staleTime:60000});
  const errors = action?.preview.validation_errors;
  const rows = canRead
    ? (drafts.data?.pages.flatMap((page) => page.items) ?? [])
    : [];
  const approvals = decisions.filter((row) => row.kind !== "mp_action");
  function show(identity: string) {
    setId(identity);
    setOpen(true);
    history.replaceState(
      history.state,
      "",
      `${location.pathname}#action=${encodeURIComponent(identity)}`,
    );
  }
  return (
    <Card
      title={t.decisions}
      subtitle={canRead ? t.pendingActions : undefined}
      className="p3-decisions"
      footer={
        rows.length + approvals.length > 5 || drafts.hasNextPage ? (
          <DrillLink href="/autopilot" title={t.allDecisions} />
        ) : undefined
      }
    >
      {canRead && (
        <QueryState
          pending={drafts.isPending}
          error={drafts.error}
          retry={() => void drafts.refetch()}
        />
      )}
      <ul className="block-list">
        {rows.slice(0, 5).map((row) => (
          <ContextMenu
            key={row.id}
            label={decisionName(row.preview, row.subject)}
            actions={objectActions({
              open: () => show(row.id),
              preview: () => show(row.id),
              code: row.id,
              href: `/#action=${encodeURIComponent(row.id)}`,
            })}
          >
            <li className="block-row" data-interaction-row>
              <span className="block-row-text">
                <span title={decisionName(row.preview, row.subject)}>
                  {t.providersNames[row.provider]} · {t.kinds[row.kind]} ·{" "}
                  {decisionName(row.preview, row.subject)}
                </span>
              </span>
              <RowActions>
                <Button size="compact" onClick={() => show(row.id)}>{t.openAction}</Button>
                <ContextMenuButton />
              </RowActions>
            </li>
          </ContextMenu>
        ))}
        {approvals.slice(0, Math.max(0, 5 - Math.min(rows.length, 5))).map((row) => (
          <li className="block-row p3-approval" key={row.id}>
            <Badge>{t.approval}</Badge>
            <span className="block-row-text">
              <span title={row.title}>{row.title}</span>
              <small>{t.approvalHint}</small>
            </span>
            <RowActions>
              <Button size="compact" onClick={() => setApprovalId(row.id)}>
                {p22.comments}
              </Button>
            </RowActions>
          </li>
        ))}
      </ul>
      {canRead && !drafts.isPending && !rows.length && !approvals.length && (
        <p className="muted">{t.noActions}</p>
      )}
      <Dialog
        open={!!approvalId}
        onOpenChange={(value) => {
          if (!value) setApprovalId(undefined);
        }}
        title={p22.comments}
        description={p22.comments}
      >
        {approvalId && (
          <ApprovalComments
            id={approvalId}
            canWrite={me.permissions.includes("approvals.create")}
          />
        )}
      </Dialog>
      <Dialog
        open={open}
        onOpenChange={(value) => {
          setOpen(value);
          if (!value)
            history.replaceState(history.state, "", location.pathname);
        }}
        title={t.preview}
        description={t.notice}
      >
        <QueryState
          pending={detail.isPending}
          error={detail.error}
          retry={() => void detail.refetch()}
        />
        {action && (
          <div className="stack">
            <h3>
              <MarketplaceTag market={action.provider}/> · {t.kinds[action.kind]} ·{" "}
              {decisionName(action.preview, action.subject)}
            </h3>
            <DecisionPreview
              preview={action.preview}
              subject={action.subject}
              attributes={category.data?.attributes}
              kind={action.kind}
            />
            {Array.isArray(errors) && errors.length > 0 && (
              <p role="alert">
                {t.validationErrors}: {errors.map(String).join(" · ")}
              </p>
            )}
            <p role="status">
              {action.status === "dry_run_ok"
                ? t.dryRun
                : ["confirmed", "running"].includes(action.status)
                  ? t.confirmed
                  : action.error || t.actionStatuses[action.status]}
            </p>
            {action.status === "draft" &&
              canConfirm &&
              action.preview.can_confirm !== false &&
              action.created_by === me.id && (
                <label>
                  {f3.reason}
                  <textarea
                    aria-label={f3.reason}
                    value={reason}
                    onChange={(e) => setReason(e.target.value)}
                  />
                </label>
              )}
            {action.status === "draft" && canConfirm && action.preview.can_confirm !== false && (
              <Button
                variant="primary"
                disabled={
                  confirm.isPending ||
                  (Array.isArray(errors) && errors.length > 0)
                }
                onClick={() => confirm.mutate()}
              >
                {t.confirm}
              </Button>
            )}
            {action.status === "confirmed" && (
              <p className="small muted">{t.dryRunHint}</p>
            )}
          </div>
        )}
      </Dialog>
    </Card>
  );
}
