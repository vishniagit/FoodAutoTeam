<<<<<<< HEAD
import { decisionResult, DecisionError } from "../autopilot/decision-result";
import DecisionPreview from "../autopilot/DecisionPreview";
import { decisionName } from "../autopilot/decision-preview";
import { f3 } from "../autopilot/f3-copy";
||||||| d70083f
=======
import { ActionFields } from "../../ui/ActionFields";
import { MarketplaceTag } from "../../ui/primitives";
import { Photo } from "../products/shared";
import { readable } from "../../i18n/readable";
>>>>>>> platform/F6a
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
import { Badge, Button, Card } from "../../ui/primitives";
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
    me.roles.some((role) =>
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
  const products = useQuery({queryKey:["platform","products","decision-names"],enabled:canRead,queryFn:()=>result(api.GET("/v3/products",{params:{query:{limit:200}}}))});
  const subjectName = (subject: string) => products.data?.items.find(product=>product.id===subject)?.name || readable(subject, "Товар");
  const factory = action?.payload.factory as {sku_id?: string; form?: {category_id?: string}} | undefined;
  const product = products.data?.items.find(product => product.id === (factory?.sku_id || action?.subject));
  const category = useQuery({queryKey:["platform","factory","category",action?.provider,factory?.form?.category_id], enabled:!!factory?.form?.category_id,
    queryFn:()=>result(api.GET("/v3/factory/categories/{category_id}",{params:{path:{category_id:factory!.form!.category_id!},query:{provider:action!.provider}}})),staleTime:60000});
  const errors = action?.preview.validation_errors;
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
    <Card title={t.decisions} className="p3-decisions">
      {canRead && (
        <>
          <h3>{t.pendingActions}</h3>
          <QueryState
            pending={drafts.isPending}
            error={drafts.error}
            retry={() => void drafts.refetch()}
          />
          <ul className="live-list">
            {drafts.data?.pages
              .flatMap((page) => page.items)
              .map((row) => (
                <ContextMenu
                  key={row.id}
<<<<<<< HEAD
                  label={decisionName(row.preview, row.subject)}
||||||| d70083f
                  label={row.subject}
=======
                  label={subjectName(row.subject)}
>>>>>>> platform/F6a
                  actions={objectActions({
                    open: () => show(row.id),
                    preview: () => show(row.id),
                    code: row.id,
                    href: `/#action=${encodeURIComponent(row.id)}`,
                  })}
                >
                  <li data-interaction-row>
                    <span>
                      {t.providersNames[row.provider]} · {t.kinds[row.kind]} ·{" "}
<<<<<<< HEAD
                      {decisionName(row.preview, row.subject)}
||||||| d70083f
                      {row.subject}
=======
                      {subjectName(row.subject)}
>>>>>>> platform/F6a
                    </span>
                    <Button onClick={() => show(row.id)}>{t.openAction}</Button>
                    <ContextMenuButton />
                  </li>
                </ContextMenu>
              ))}
          </ul>
          {drafts.data?.pages.every((page) => !page.items.length) && (
            <p className="muted">{t.noActions}</p>
          )}
          {drafts.hasNextPage && (
            <Button
              disabled={drafts.isFetchingNextPage}
              onClick={() => void drafts.fetchNextPage()}
            >
              {t.loadMore}
            </Button>
          )}
        </>
      )}
      {decisions
        .filter((row) => row.kind !== "mp_action")
        .map((row) => (
          <div className="p3-approval" key={row.id}>
            <Badge>{t.approval}</Badge>
            <span>{row.title}</span>
            <small className="muted">{t.approvalHint}</small>
            <Button onClick={() => setApprovalId(row.id)}>
              {p22.comments}
            </Button>
          </div>
        ))}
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
            {product && <Photo product={product}/>}
            <h3>
<<<<<<< HEAD
              {t.providersNames[action.provider]} · {t.kinds[action.kind]} ·{" "}
              {decisionName(action.preview, action.subject)}
||||||| d70083f
              {t.providersNames[action.provider]} · {t.kinds[action.kind]} ·{" "}
              {action.subject}
=======
              <MarketplaceTag market={action.provider}/> · {t.kinds[action.kind]} ·{" "}
              {subjectName(action.subject)}
>>>>>>> platform/F6a
            </h3>
<<<<<<< HEAD
            <DecisionPreview
              preview={action.preview}
              subject={action.subject}
            />
||||||| d70083f
            <div className="p3-preview">
              <section>
                <h3>{t.before}</h3>
                <pre>
                  {action.preview.before == null
                    ? t.noData
                    : JSON.stringify(action.preview.before, null, 2)}
                </pre>
              </section>
              <section>
                <h3>{t.after}</h3>
                <pre>
                  {action.preview.after == null
                    ? t.noData
                    : JSON.stringify(action.preview.after, null, 2)}
                </pre>
              </section>
            </div>
=======
            <div className="p3-preview">
              <section>
                <h3>{t.before}</h3>
                <ActionFields value={action.preview.before} attributes={category.data?.attributes}/>
              </section>
              <section>
                <h3>{t.after}</h3>
                <ActionFields value={action.preview.after} attributes={category.data?.attributes}/>
              </section>
            </div>
>>>>>>> platform/F6a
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
            {action.status === "draft" && canConfirm && (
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
