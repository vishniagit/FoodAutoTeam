import { useState } from "react";
import {
  ContextMenu,
  ContextMenuButton,
  objectActions,
} from "../../ui/ContextMenu";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "../../api/client";
import { result } from "./request";
import { QueryState } from "../../shell/Screens";
import { Badge, Button, Card, EmptyState } from "../../ui/primitives";
import { Dialog } from "../../ui/overlays";
import { f } from "./copy";
import {
  marketName,
  statusName,
  attributeText,
  type Action,
  type Form,
} from "./model";

export function ActionDetail({
  id,
  canConfirm,
  close,
  open,
}: {
  id: string;
  canConfirm: boolean;
  close: () => void;
  open: (id: string) => void;
}) {
  const client = useQueryClient();
  const query = useQuery({
    queryKey: ["platform", "factory", "action", id],
    queryFn: () =>
      result(
        api.GET("/v3/actions/{identity}", {
          params: { path: { identity: id } },
        }),
      ),
    refetchInterval: 2000,
  });
  const change = useMutation({
    mutationFn: (cancel: boolean) =>
      result(
        api.POST(
          cancel
            ? "/v3/actions/{identity}/cancel"
            : "/v3/actions/{identity}/confirm",
          {
            params: { path: { identity: id } },
            body: { version: query.data!.version },
          },
        ),
      ),
    onSuccess: () =>
      client.invalidateQueries({ queryKey: ["platform", "factory"] }),
  });
  const a = query.data;
  const form = (a?.payload.factory as { form?: Form } | undefined)?.form;
  const category = useQuery({
    queryKey: [
      "platform",
      "factory",
      "category",
      form?.provider,
      form?.category_id,
    ],
    enabled: Boolean(form?.category_id),
    queryFn: () =>
      result(
        api.GET("/v3/factory/categories/{category_id}", {
          params: {
            path: { category_id: form!.category_id },
            query: { provider: form!.provider },
          },
        }),
      ),
    staleTime: 60_000,
  });
  const before = (a?.preview.before ?? {}) as Record<string, unknown>;
  const after = (a?.preview.after ?? {}) as Record<string, unknown>;
  const card = (value: Record<string, unknown>) => {
    const v = (value.card ?? value) as Record<string, unknown>;
    const attrs = (v.characteristics ??
      v.attributes ??
      v.parameterValues ??
      []) as Record<string, unknown>[];
    const text = (entry: unknown): string => {
      if (Array.isArray(entry)) return entry.map(text).join(", ");
      if (entry && typeof entry === "object") {
        const e = entry as Record<string, unknown>;
        return text(e.value ?? e.dictionary_value_id ?? e.valueId ?? "—");
      }
      return String(entry ?? "—");
    };
    return (
      <>
        <h3>
          {String(
            v.title ??
              v.name ??
              (value.exists === false ? f.newCard : f.noData),
          )}
        </h3>
        <p>
          {String(
            v.description ??
              text(attrs.find((a) => String(a.id) === "4191")?.values) ??
              "—",
          )}
        </p>
        <details>
          <summary>{f.attributes}</summary>
          <dl>
            {attrs.map((attr, i) => {
              const key = String(attr.id ?? attr.parameterId ?? i);
              const label =
                category.data?.attributes.find((a) => a.id === key)?.name ??
                String(attr.name ?? f.attributes);
              return (
                <div key={key}>
                  <dt>{label}</dt>
                  <dd>
                    {attributeText(
                      category.data,
                      key,
                      text(attr.values ?? attr.value ?? attr.valueId),
                    )}
                  </dd>
                </div>
              );
            })}
          </dl>
          {Array.isArray(value.media) && (
            <p>
              {f.photos}: {value.media.length}
            </p>
          )}
        </details>
      </>
    );
  };
  return (
    <Dialog
      open
      onOpenChange={(v) => {
        if (!v) close();
      }}
      title={f.diff}
      description={f.designer}
    >
      <QueryState
        pending={query.isPending}
        error={query.error}
        retry={() => void query.refetch()}
      />
      {a && (
        <div className="stack">
          <Badge>{statusName(a.status)}</Badge>
          {Array.isArray(a.preview.media_links) &&
            a.preview.media_links.length > 0 && (
              <section aria-label={f.publicLinks}>
                <h3>{f.publicLinks}</h3>
                <ul>
                  {a.preview.media_links.map(
                    (link: unknown) =>
                      typeof link === "string" && (
                        <li key={link}>
                          <a
                            href={link}
                            target="_blank"
                            rel="noreferrer"
                            style={{ overflowWrap: "anywhere" }}
                          >
                            {link}
                          </a>
                        </li>
                      ),
                  )}
                </ul>
              </section>
            )}
          <div className="p10-diff">
            <section>
              <h3>{f.before}</h3>
              {card(before)}
            </section>
            <section>
              <h3>{f.after}</h3>
              {card(after)}
            </section>
          </div>
          {Array.isArray(a.preview.validation_errors) &&
            a.preview.validation_errors.map((e: unknown) => (
              <p role="alert" key={String(e)}>
                {String(e)}
              </p>
            ))}
          {a.error && <p role="alert">{a.error}</p>}
          {Array.isArray(a.preview.validation_warnings) &&
            a.preview.validation_warnings.map((warning: unknown) => (
              <p className="p10-warning" key={String(warning)}>
                {String(warning)}
              </p>
            ))}
          {a.status === "dry_run_ok" &&
            typeof a.response.reason === "string" && (
              <p role="status">{a.response.reason}</p>
            )}
          {typeof a.response.media_action_id === "string" && (
            <Button onClick={() => open(a.response.media_action_id as string)}>
              {f.mediaFollowup}
            </Button>
          )}
          {typeof a.response.media_followup_reason === "string" && (
            <p role="alert">{a.response.media_followup_reason}</p>
          )}
          <p className="small muted">{f.moderation}</p>
          {a.status === "draft" && (
            <div className="inline">
              <Button
                variant="primary"
                disabled={
                  !canConfirm ||
                  change.isPending ||
                  Boolean((a.preview.validation_errors as unknown[])?.length) ||
                  a.preview.publication_blocked === true
                }
                onClick={() => change.mutate(false)}
              >
                {f.confirm}
              </Button>
              <Button
                disabled={change.isPending}
                onClick={() => change.mutate(true)}
              >
                {f.cancel}
              </Button>
            </div>
          )}
          {change.error && <p role="alert">{change.error.message}</p>}
        </div>
      )}
    </Dialog>
  );
}

export default function Actions({
  canConfirm,
  select,
  created = [],
}: {
  canConfirm: boolean;
  select: (sku: string) => void;
  created?: Action[];
}) {
  const [id, setId] = useState<string | null>(() =>
    new URLSearchParams(location.search).get("action"),
  );
  const query = useQuery({
    queryKey: ["platform", "factory", "queue"],
    queryFn: () => result(api.GET("/v3/factory/queue")),
    refetchInterval: 5000,
  });
  return (
    <Card title={f.queue}>
      <QueryState
        pending={query.isPending}
        error={query.error}
        retry={() => void query.refetch()}
      />
      {query.data && !query.data.items.length && (
        <EmptyState title={f.empty} reason={query.data.reason ?? f.noData} />
      )}
      <ul className="live-list">
        {query.data?.items.map((item) => (
          <ContextMenu
            key={item.id}
            label={item.title}
            actions={objectActions({
              open: item.action_id
                ? () => setId(item.action_id!)
                : item.sku_id
                  ? () => select(item.sku_id!)
                  : undefined,
              preview: item.action_id
                ? () => setId(item.action_id!)
                : undefined,
              code: item.id,
              href: item.action_id
                ? `/factory?tab=queue&action=${encodeURIComponent(item.action_id)}`
                : undefined,
            })}
          >
            <li data-interaction-row>
              <ContextMenuButton />
              <div>
                <strong>{item.title}</strong>
                <p className="small muted">
                  {f.stages[item.stage]} ·{" "}
                  {item.provider ? marketName(item.provider) : "—"} ·{" "}
                  {statusName(item.status)}
                </p>
              </div>
              {item.action_id ? (
                <Button onClick={() => setId(item.action_id!)}>{f.open}</Button>
              ) : (
                item.sku_id && (
                  <Button onClick={() => select(item.sku_id!)}>
                    {f.wizard}
                  </Button>
                )
              )}
              {!item.sku_id && item.task_id && (
                <Button asChild>
                  <a href={`/tasks/${encodeURIComponent(item.task_id)}`}>
                    {f.task}
                  </a>
                </Button>
              )}
            </li>
          </ContextMenu>
        ))}
      </ul>
      {created.map((a) => (
        <Button key={a.id} onClick={() => setId(a.id)}>
          {marketName(a.provider)} · {f.open}
        </Button>
      ))}
      {id && (
        <ActionDetail
          id={id}
          canConfirm={canConfirm}
          close={() => setId(null)}
          open={setId}
        />
      )}
    </Card>
  );
}
