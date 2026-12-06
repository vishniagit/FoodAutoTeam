import { AIAvailabilityNotice, useAIAvailability } from "../../ui/AIAvailability";
import { useEffect, useRef, useState } from "react";
import { AiProgress, aiPhase } from "../../ui/AiProgress";
import { u22 } from "../../i18n/u22";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../api/client";
import type { components } from "../../api/schema";
import type { Me } from "../../shell/model";
import { imageResult as result } from "./images-api";
import { useDrillDown, useScreenParams } from "../../experience/Navigation";
import {
  Badge,
  Button,
  Card,
  Input,
  PageHeader,
  Segmented,
  Skeleton,
  Textarea,
} from "../../ui/primitives";
import { imagesCopy as t, imagesHref, type CardKind } from "./images-copy";
import {
  KINDS,
  activeJob,
  isKind,
  jobSince,
  queuePosition,
  type ImageJob,
} from "./images-model";
import ImagesHome, { HISTORY_ALL } from "./ImagesHome";
import KindArt from "./KindArt";
import { normalizePhoto, photoHref } from "./photo-image";
import { projectAge } from "./project-age";
import "./images.css";

type Request = components["schemas"]["StudioImageRequest"];

export default function Images({ me, sku }: { me: Me; sku: string }) {
  return sku ? <ProductImages me={me} sku={sku} /> : <ImagesHome me={me} />;
}

/** E26: one product — settings on the left, the result and its variants on the right. */
function ProductImages({ me, sku }: { me: Me; sku: string }) {
  const go = useDrillDown(),
    params = useScreenParams(),
    client = useQueryClient();
  const writable = me.permissions.includes("content.write");
  const ai = useAIAvailability("card_images", t.generate, writable);
  const requested = params.get("kind");
  const [mode, setMode] = useState<Request["mode"]>("create"),
    [prompt, setPrompt] = useState(() =>
      (params.get("prompt") ?? "").slice(0, 1600),
    ),
    [kind, setKind] = useState<CardKind>(
      isKind(requested) ? requested : "hero",
    ),
    [keepLogo, setKeepLogo] = useState(false),
    [source, setSource] = useState(""),
    [rights, setRights] = useState(""),
    [page, setPage] = useState(0),
    [selectedId, setSelectedId] = useState(params.get("job") ?? ""),
    [selected, setSelected] = useState<ImageJob | null>(null),
    [saved, setSaved] = useState(""),
    [task, setTask] = useState<"" | "generate" | "save" | "upload">(""),
    [error, setError] = useState("");
  const busy = !!task;
  const pending = useRef(false),
    attempt = useRef<{ signature: string; key: string } | null>(null);
  const product = useQuery({
    queryKey: ["platform", "factory", "product", sku],
    queryFn: ({ signal }) =>
      result(
        api.GET("/v3/factory/products/{sku}", {
          params: { path: { sku } },
          signal,
        }),
      ),
    staleTime: 60_000,
  });
  const availability = useQuery({
    queryKey: ["platform", "images", "status"],
    queryFn: ({ signal }) =>
      result(api.GET("/v3/editor/images/status", { signal })),
    refetchInterval: 30_000,
  });
  const history = useQuery({
    queryKey: ["platform", "images", "history", sku],
    queryFn: ({ signal }) =>
      result(
        api.GET("/v3/editor/images/history", {
          params: { query: { sku_id: sku, limit: 8 } },
          signal,
        }),
      ),
    refetchInterval: (query) =>
      query.state.data?.items.some(activeJob) ? 2000 : false,
  });
  const library = useQuery({
    queryKey: ["platform", "editor", sku],
    enabled: writable,
    queryFn: ({ signal }) =>
      result(
        api.GET("/v3/editor/workspace/{sku_id}", {
          params: { path: { sku_id: sku } },
          signal,
        }),
      ),
  });
  const job = useQuery({
    queryKey: ["platform", "images", "job", selectedId],
    enabled: !!selectedId && (!selected || activeJob(selected)),
    queryFn: async ({ signal }) => {
      const value = await result(
        api.GET("/v3/editor/images/{job_id}", {
          params: { path: { job_id: selectedId } },
          signal,
        }),
      );
      if (!("message" in value)) throw Error(t.error);
      return value;
    },
    refetchInterval: (q) =>
      q.state.data && !activeJob(q.state.data) ? false : 1500,
  });
  const items = history.data?.items ?? [];
  const current: ImageJob | null =
    (job.data?.id === selectedId ? job.data : null) ??
    selected ??
    (!writable ? (items[0] ?? null) : null);
  const running =
    (!!current && activeJob(current)) || items.some(activeJob);
  // The shared queue tells a waiting job its position (one generation at a time).
  const shared = useQuery({
    queryKey: HISTORY_ALL,
    enabled: !!current && current.status === "queued",
    queryFn: ({ signal }) =>
      result(
        api.GET("/v3/editor/images/history", {
          params: { query: { limit: 12 } },
          signal,
        }),
      ),
    refetchInterval: 3000,
  });
  const position =
    current && current.status === "queued"
      ? queuePosition(shared.data?.items ?? [], current.id)
      : null;
  const sources = library.data?.assets ?? [];
  const needsSource = mode === "edit" || keepLogo;
  const isSaved =
    !!current && (current.saved || (!!saved && saved === current.asset_id));
  // Settings of an opened job fill an empty form, so «Сделать ещё вариант» repeats it.
  const adopt = (item: ImageJob) => {
    if (!prompt.trim() && item.prompt) setPrompt(item.prompt.slice(0, 1600));
    if (!prompt.trim() && isKind(item.card_kind)) setKind(item.card_kind);
  };
  const opened = job.data?.id === selectedId ? job.data : null;
  useEffect(() => {
    if (opened) adopt(opened);
    // Only when a requested job arrives; later edits stay the user's.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [opened?.id]);
  const select = (item: ImageJob | null) => {
    setSelected(item);
    setSelectedId(item?.id ?? "");
    setSaved("");
    if (item) adopt(item);
  };
  async function generate() {
    if (!writable || !ai.available || pending.current || running) return;
    pending.current = true;
    setTask("generate");
    setError("");
    const body = {
      sku_id: sku,
      mode,
      prompt: prompt.trim(),
      card_kind: kind,
      keep_logo: keepLogo,
      source_asset_id: source || null,
    };
    const signature = JSON.stringify(body);
    if (attempt.current?.signature !== signature)
      attempt.current = { signature, key: crypto.randomUUID() };
    try {
      const value = await result(
        api.POST("/v3/editor/images", {
          body: { ...body, idempotency_key: attempt.current!.key },
        }),
      );
      select(value);
      await Promise.all([
        history.refetch(),
        client.invalidateQueries({ queryKey: HISTORY_ALL }),
      ]);
    } catch (err) {
      setError(err instanceof Error ? err.message : t.error);
    } finally {
      pending.current = false;
      setTask("");
    }
  }
  async function save() {
    if (!current || pending.current) return;
    pending.current = true;
    setTask("save");
    setError("");
    try {
      const asset = await result(
        api.POST("/v3/editor/images/{job_id}/save", {
          params: { path: { job_id: current.id } },
        }),
      );
      setSaved(asset.id);
      await Promise.all([
        client.invalidateQueries({ queryKey: ["platform", "design", sku] }),
        client.invalidateQueries({ queryKey: ["platform", "editor", sku] }),
        client.invalidateQueries({
          queryKey: ["platform", "editor", "media", sku],
        }),
        client.invalidateQueries({ queryKey: ["platform", "images", "history"] }),
        client.invalidateQueries({ queryKey: ["platform", "editor", "picker"] }),
      ]);
    } catch (err) {
      setError(err instanceof Error ? err.message : t.error);
    } finally {
      pending.current = false;
      setTask("");
    }
  }
  async function upload(file: File) {
    if (pending.current) return;
    pending.current = true;
    setTask("upload");
    setError("");
    try {
      const photo = await normalizePhoto(file);
      const asset = await result(
        api.POST("/v3/editor/assets", {
          body: {
            sku_id: sku,
            name: file.name.slice(0, 200),
            rights: rights.trim(),
            image: photo.png,
          },
        }),
      );
      setSource(asset.id);
      setPage(0);
      await library.refetch();
    } catch (err) {
      setError(err instanceof Error ? err.message : t.error);
    } finally {
      pending.current = false;
      setTask("");
    }
  }
  const variant = () => {
    attempt.current = null;
    void generate();
  };
  const label = product.data
    ? `${product.data.code} · ${product.data.name}`
    : t.subtitle;
  const disabled =
    !ai.available ||
    !availability.data?.runner_ready ||
    busy ||
    running ||
    prompt.trim().length < 3 ||
    (needsSource && !source);
  return (
    <section className="images-section e26-product-view">
      <PageHeader
        title={t.title}
        subtitle={label}
        action={<Button onClick={() => go(imagesHref())}>{t.change}</Button>}
      />
      {!writable && <p role="status">{t.readonly}</p>}
      <div className={`e26-panels ${writable ? "" : "e26-panels-single"}`}>
        {writable && (
          <Card title={t.settings} className="e26-card e26-settings">
            <div className="e26-body">
              <Segmented
                label={t.modeLabel}
                value={mode}
                onChange={setMode}
                items={[
                  { value: "create", label: t.create },
                  { value: "edit", label: t.edit },
                ]}
              />
              <fieldset className="e26-fieldset">
                <legend>{t.kind}</legend>
                <div className="e26-kinds">
                  {KINDS.map((value) => (
                    <button
                      type="button"
                      key={value}
                      className="e26-kind"
                      aria-pressed={kind === value}
                      onClick={() => setKind(value)}
                    >
                      <KindArt kind={value} />
                      <span>{t.kinds[value]}</span>
                    </button>
                  ))}
                </div>
              </fieldset>
              <Textarea
                label={t.prompt}
                hint={t.promptHint}
                value={prompt}
                maxLength={1600}
                rows={4}
                onChange={(e) => setPrompt(e.target.value)}
              />
              <div className="e26-prompts" role="group" aria-label={t.examples}>
                {t.kindPrompts[kind].map((suggestion) => (
                  <button
                    type="button"
                    key={suggestion}
                    className="e26-prompt"
                    aria-pressed={prompt === suggestion}
                    onClick={() => setPrompt(suggestion)}
                  >
                    {suggestion}
                  </button>
                ))}
              </div>
              <label className="images-checkbox">
                <input
                  type="checkbox"
                  checked={keepLogo}
                  onChange={(e) => setKeepLogo(e.target.checked)}
                />
                {t.logo}
              </label>
              {keepLogo && <p className="e26-meta">{t.logoHint}</p>}
              <section className="e26-source" aria-label={t.source}>
                <h3>{needsSource ? t.source : t.sourceOptional}</h3>
                <p className="e26-meta">
                  {needsSource ? t.sourceHint : t.sourceCreateHint}
                </p>
                {library.isPending && <Skeleton rows={2} />}
                {library.error && <p role="alert">{library.error.message}</p>}
                {library.data && !sources.length && (
                  <p className="e26-meta">{t.emptySource}</p>
                )}
                {!!sources.length && (
                  <div className="e26-sources">
                    {!needsSource && (
                      <button
                        type="button"
                        className="e26-source-item e26-source-none"
                        aria-pressed={!source}
                        onClick={() => setSource("")}
                      >
                        <span>{t.noSource}</span>
                      </button>
                    )}
                    {sources.slice(page * 8, page * 8 + 8).map((asset) => (
                      <button
                        type="button"
                        className="e26-source-item"
                        key={asset.id}
                        aria-label={t.selected + asset.name}
                        title={asset.name}
                        aria-pressed={source === asset.id}
                        onClick={() => setSource(asset.id)}
                      >
                        <img src={asset.image_url} alt="" loading="lazy" />
                      </button>
                    ))}
                  </div>
                )}
                {sources.length > 8 && (
                  <div className="button-group">
                    <Button
                      size="compact"
                      disabled={!page}
                      onClick={() => setPage((p) => p - 1)}
                    >
                      {t.previous}
                    </Button>
                    <Button
                      size="compact"
                      disabled={(page + 1) * 8 >= sources.length}
                      onClick={() => setPage((p) => p + 1)}
                    >
                      {t.next}
                    </Button>
                  </div>
                )}
                <Input
                  label={t.rights}
                  value={rights}
                  onChange={(e) => setRights(e.target.value)}
                  hint={t.rightsHint}
                  maxLength={2000}
                />
                <Input
                  label={t.upload}
                  type="file"
                  accept="image/png,image/jpeg,image/webp"
                  disabled={busy || rights.trim().length < 3}
                  onChange={(e) => {
                    const file = e.target.files?.[0];
                    if (file) void upload(file);
                    e.target.value = "";
                  }}
                />
              </section>
              {availability.isPending && <Skeleton rows={1} />}
              {availability.error && (
                <p role="alert" className="e26-line">
                  <span>{t.unavailable}</span>
                  <Button
                    size="compact"
                    onClick={() => void availability.refetch()}
                  >
                    {t.retry}
                  </Button>
                </p>
              )}
              <AIAvailabilityNotice availability={ai} />
              {ai.available && availability.data?.reason && (
                <p role="status" className="e26-line">
                  <span>{availability.data.reason}</span>
                  <Button
                    size="compact"
                    onClick={() => void availability.refetch()}
                  >
                    {t.retry}
                  </Button>
                </p>
              )}
              <Button
                variant="primary"
                className="e26-generate"
                busy={task === "generate" || running}
                disabled={disabled}
                title={running ? t.waitRunning : undefined}
                onClick={() => void generate()}
              >
                {task === "generate" ? t.busy : t.generate}
              </Button>
            </div>
          </Card>
        )}
        <Card
          title={t.result}
          className="e26-card e26-result"
          aside={
            current ? (
              <Badge
                title={current.status === "done" && isSaved ? t.savedHint : undefined}
                tone={
                  current.status === "failed"
                    ? "danger"
                    : current.status === "done"
                      ? isSaved
                        ? "success"
                        : "neutral"
                      : "info"
                }
              >
                {current.status === "done" && isSaved
                  ? t.savedShort
                  : t.status[current.status]}
              </Badge>
            ) : undefined
          }
        >
          <div className="e26-body">
            {current && current.status !== "done" && (
              <AiProgress
                phase={aiPhase(current.status)}
                label={
                  position && position > 0
                    ? t.queuePosition(position)
                    : undefined
                }
                since={jobSince(current) ?? jobStart(current.id)}
                detail={
                  current.status === "queued" && position
                    ? t.queueWait
                    : current.message
                }
                error={current.error || current.message}
                expected={u22.ai.typicalImages}
                onRetry={writable && ai.available ? variant : undefined}
              />
            )}
            <div
              className="e26-preview"
              data-state={current?.status ?? "empty"}
            >
              {current?.image_url ? (
                <img src={current.image_url} alt={t.result} />
              ) : (
                <div className="e26-preview-empty">
                  <KindArt
                    kind={
                      current && isKind(current.card_kind)
                        ? current.card_kind
                        : kind
                    }
                  />
                  {!current && (
                    <>
                      <strong>{t.resultEmpty}</strong>
                      <span className="e26-meta">{t.resultEmptyHint}</span>
                    </>
                  )}
                </div>
              )}
            </div>
            {current?.status === "done" && (
              <p role="status" className="e26-meta">
                {current.message}
              </p>
            )}
            {current?.error && current.status !== "failed" && (
              <p role="alert">{current.error}</p>
            )}
            {current?.status === "done" && writable && (
              <div className="button-group e26-result-actions">
                <Button
                  variant="primary"
                  disabled={busy || isSaved}
                  busy={task === "save"}
                  onClick={() => void save()}
                >
                  {isSaved ? t.saved : t.save}
                </Button>
                <Button
                  disabled={disabled}
                  busy={task === "generate"}
                  onClick={variant}
                >
                  {t.variant}
                </Button>
                <Button
                  onClick={() => go(photoHref(sku, current.asset_id ?? ""))}
                >
                  {t.photo}
                </Button>
              </div>
            )}
            {job.error && (
              <p role="alert" className="e26-line">
                <span>{job.error.message}</span>
                <Button size="compact" onClick={() => void job.refetch()}>
                  {t.retry}
                </Button>
              </p>
            )}
            {error && <p role="alert">{error}</p>}
            <section className="e26-variants" aria-label={t.variants}>
              <div className="e26-subhead">
                <h3>{t.variants}</h3>
                <Button size="compact" onClick={() => void history.refetch()}>
                  {t.refresh}
                </Button>
              </div>
              {history.isPending && <Skeleton rows={1} />}
              {history.error && (
                <p role="alert">{history.error.message}</p>
              )}
              {history.data && !items.length && (
                <p className="e26-meta">{t.noVariants}</p>
              )}
              {!!items.length && (
                <ul className="e26-variant-list">
                  {items.map((item) => (
                    <li key={`${item.id}:${item.asset_id ?? ""}`}>
                      <button
                        type="button"
                        className="e26-variant"
                        aria-pressed={current?.id === item.id}
                        aria-label={`${t.status[item.status]}: ${item.message}`}
                        title={item.message}
                        onClick={() => select(item)}
                      >
                        {item.image_url ? (
                          <img src={item.image_url} alt="" loading="lazy" />
                        ) : (
                          <KindArt
                            kind={isKind(item.card_kind) ? item.card_kind : "hero"}
                          />
                        )}
                        <span className="e26-variant-meta">
                          {item.status === "done"
                            ? item.created_at
                              ? projectAge(item.created_at)
                              : t.status.done
                            : t.status[item.status]}
                        </span>
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          </div>
        </Card>
      </div>
    </section>
  );
}
/** Jobs without a server start time: remember when this browser first saw the job (survives tab switches). */
const starts = new Map<string, number>();
function jobStart(id: string) {
  if (!starts.has(id)) {
    let value = Date.now();
    try {
      const saved = Number(sessionStorage.getItem(`ai-image-start:${id}`));
      if (saved > 0) value = saved;
      else sessionStorage.setItem(`ai-image-start:${id}`, String(value));
    } catch {
      /* storage unavailable */
    }
    starts.set(id, value);
  }
  return starts.get(id)!;
}
