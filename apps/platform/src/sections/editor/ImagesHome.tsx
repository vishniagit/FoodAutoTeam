import { useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api } from "../../api/client";
import type { Me } from "../../shell/model";
import { useDrillDown } from "../../experience/Navigation";
import { AiProgress, aiPhase } from "../../ui/AiProgress";
import { u22 } from "../../i18n/u22";
import { Badge, Button, Card, PageHeader, Skeleton } from "../../ui/primitives";
import { imageResult as result } from "./images-api";
import { imagesCopy as t, imagesHref, type CardKind } from "./images-copy";
import {
  KINDS,
  galleryItems,
  isKind,
  jobSince,
  queue,
  type ImageJob,
} from "./images-model";
import KindArt from "./KindArt";
import ProductPicker from "./ProductPicker";
import { projectAge } from "./project-age";

export const HISTORY_ALL = ["platform", "images", "history", "all"] as const;

/** E26: «Изображения» without a product — queue, product picker, recent gallery and templates. */
export default function ImagesHome({ me }: { me: Me }) {
  const go = useDrillDown(),
    client = useQueryClient();
  const writable = me.permissions.includes("content.write");
  const picker = useRef<HTMLDivElement>(null);
  const [template, setTemplate] = useState<{
    kind: CardKind;
    prompt: string;
  } | null>(null);
  const [saving, setSaving] = useState("");
  const history = useQuery({
    queryKey: HISTORY_ALL,
    queryFn: ({ signal }) =>
      result(
        api.GET("/v3/editor/images/history", {
          params: { query: { limit: 12 } },
          signal,
        }),
      ),
    refetchInterval: (query) =>
      query.state.data?.items.some(
        (job) => job.status === "queued" || job.status === "running",
      )
        ? 3000
        : 30_000,
  });
  const items = history.data?.items ?? [];
  const waiting = queue(items),
    gallery = galleryItems(items);
  const name = (job: ImageJob) => job.sku_name || t.noName;
  const kindName = (job: ImageJob) =>
    isKind(job.card_kind) ? t.kinds[job.card_kind] : t.cardImage;
  const focusPicker = () => {
    const host = picker.current;
    host?.scrollIntoView?.({ block: "start", behavior: "smooth" });
    host?.querySelector<HTMLInputElement>("input")?.focus({ preventScroll: true });
  };
  const choose = (kind: CardKind, prompt: string) => {
    setTemplate({ kind, prompt });
    focusPicker();
  };
  const open = (job: ImageJob) =>
    go(imagesHref(job.sku_id, { job: job.id }));
  const repeat = (job: ImageJob) =>
    go(
      imagesHref(job.sku_id, {
        kind: job.card_kind ?? undefined,
        prompt: job.prompt ?? undefined,
      }),
    );
  async function save(job: ImageJob) {
    if (saving) return;
    setSaving(job.id);
    try {
      await result(
        api.POST("/v3/editor/images/{job_id}/save", {
          params: { path: { job_id: job.id } },
        }),
      );
      toast.success(t.saved);
      await Promise.all([
        client.invalidateQueries({ queryKey: HISTORY_ALL }),
        client.invalidateQueries({ queryKey: ["platform", "editor", "picker"] }),
        client.invalidateQueries({
          queryKey: ["platform", "editor", "media", job.sku_id],
        }),
      ]);
    } catch (error) {
      toast.error(error instanceof Error ? error.message : t.error);
    } finally {
      setSaving("");
    }
  }
  return (
    <section className="images-section e26-home">
      <PageHeader
        title={t.title}
        subtitle={t.homeSubtitle}
        action={
          writable ? (
            <Button variant="primary" onClick={focusPicker}>
              {t.start}
            </Button>
          ) : undefined
        }
      />
      {!writable && <p role="status">{t.readonly}</p>}
      {waiting.length > 0 && (
        <Card
          title={t.queueTitle}
          className="e26-card e26-queue"
          aside={<Badge tone="info">{waiting.length}</Badge>}
        >
          <ul className="e26-body e26-queue-list">
            {waiting.map(({ job, position }) => (
              <li key={job.id}>
                <KindArt
                  kind={isKind(job.card_kind) ? job.card_kind : "hero"}
                  className="e26-queue-art"
                />
                <AiProgress
                  phase={aiPhase(job.status)}
                  label={position > 0 ? t.queuePosition(position) : undefined}
                  since={jobSince(job)}
                  detail={`${name(job)} · ${kindName(job)}${position > 0 ? ` · ${t.queueWait}` : ""}`}
                  expected={position === 0 ? u22.ai.typicalImages : undefined}
                />
                <Button size="compact" onClick={() => open(job)}>
                  {t.open}
                </Button>
              </li>
            ))}
          </ul>
        </Card>
      )}
      <div className="e26-row">
        <ProductPicker
          searchRef={picker}
          onPick={(product) =>
            go(
              imagesHref(product.id, {
                kind: template?.kind,
                prompt: template?.prompt,
              }),
            )
          }
          notice={
            template && (
              <p role="status" className="e26-line e26-template-notice">
                <span>
                  {t.templateChosen}: <strong>{t.kinds[template.kind]}</strong>
                  {template.prompt && ` · «${template.prompt}»`}
                </span>
                <Button size="compact" onClick={() => setTemplate(null)}>
                  {t.templateClear}
                </Button>
              </p>
            )
          }
        />
        <Card title={t.recentTitle} className="e26-card e26-recent">
          <div className="e26-body">
            {history.isPending ? (
              <Skeleton rows={3} />
            ) : history.error ? (
              <p role="alert" className="e26-line">
                <span>{history.error.message}</span>
                <Button size="compact" onClick={() => void history.refetch()}>
                  {t.retry}
                </Button>
              </p>
            ) : !gallery.length ? (
              <p className="e26-line">
                <span>{t.recentEmpty}</span>
                <Button size="compact" onClick={focusPicker}>
                  {t.recentAction}
                </Button>
              </p>
            ) : (
              <ul className="e26-gallery" aria-label={t.recentTitle}>
                {gallery.map((job) => (
                  <li key={`${job.id}:${job.asset_id ?? ""}`} className="e26-shot">
                    <button
                      type="button"
                      className="e26-shot-image"
                      aria-label={t.openJob(name(job))}
                      onClick={() => open(job)}
                    >
                      {job.image_url ? (
                        <img src={job.image_url} alt="" />
                      ) : (
                        <KindArt
                          kind={isKind(job.card_kind) ? job.card_kind : "hero"}
                        />
                      )}
                      <span className="e26-shot-status">
                        <Badge
                          title={job.status === "done" && job.saved ? t.savedHint : undefined}
                          tone={
                            job.status === "failed"
                              ? "danger"
                              : job.saved
                                ? "success"
                                : "neutral"
                          }
                        >
                          {job.status === "done" && job.saved
                            ? t.savedShort
                            : t.status[job.status]}
                        </Badge>
                      </span>
                    </button>
                    <strong className="e26-clamp" title={name(job)}>
                      {name(job)}
                    </strong>
                    <span className="e26-meta">
                      {kindName(job)}
                      {job.created_at && ` · ${projectAge(job.created_at)}`}
                    </span>
                    {writable && (
                      <div className="e26-shot-actions">
                        {job.status === "done" && (
                          <Button
                            size="compact"
                            title={job.saved ? t.savedHint : undefined}
                            disabled={job.saved || !!saving}
                            busy={saving === job.id}
                            onClick={() => void save(job)}
                          >
                            {job.saved ? t.savedShort : t.saveShort}
                          </Button>
                        )}
                        <Button
                          size="compact"
                          title={t.repeatLong}
                          onClick={() => repeat(job)}
                        >
                          {t.repeat}
                        </Button>
                      </div>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </div>
        </Card>
      </div>
      <Card
        title={t.templatesTitle}
        subtitle={t.templatesHint}
        className="e26-card e26-templates"
      >
        <ul className="e26-body e26-template-grid">
          {KINDS.map((kind) => (
            <li
              key={kind}
              className="e26-template"
              data-active={template?.kind === kind || undefined}
            >
              <KindArt kind={kind} className="e26-template-art" />
              <div className="e26-template-text">
                <strong>{t.kinds[kind]}</strong>
                <span className="e26-meta">{t.kindText[kind]}</span>
                <div className="e26-prompts">
                  {t.kindPrompts[kind].map((prompt) => (
                    <button
                      type="button"
                      key={prompt}
                      className="e26-prompt"
                      aria-pressed={template?.prompt === prompt}
                      onClick={() => choose(kind, prompt)}
                    >
                      {prompt}
                    </button>
                  ))}
                </div>
              </div>
            </li>
          ))}
        </ul>
      </Card>
    </section>
  );
}
