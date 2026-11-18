import { useRef, useState } from "react";
import { AiProgress, aiPhase } from "../../ui/AiProgress";
import { u22 } from "../../i18n/u22";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../api/client";
import type { components } from "../../api/schema";
import type { Me } from "../../shell/model";
import { imageResult as result } from "./images-api";
import { useDrillDown } from "../../experience/Navigation";
import { Button, Input, PageHeader, Skeleton } from "../../ui/primitives";
import { imagesCopy as t } from "./images-copy";
import { normalizePhoto, photoHref } from "./photo-image";
import "./images.css";

type Request = components["schemas"]["StudioImageRequest"];
type Job = components["schemas"]["StudioImageJob"];

export default function Images({ me, sku }: { me: Me; sku: string }) {
  const go = useDrillDown(),
    client = useQueryClient();
  const writable = me.permissions.includes("content.write");
  const [mode, setMode] = useState<Request["mode"]>("create"),
    [prompt, setPrompt] = useState(""),
    [kind, setKind] = useState<Request["card_kind"]>("hero"),
    [keepLogo, setKeepLogo] = useState(false),
    [source, setSource] = useState(""),
    [rights, setRights] = useState(""),
    [cursor, setCursor] = useState<string | undefined>(),
    [previous, setPrevious] = useState<(string | undefined)[]>([]),
    [selected, setSelected] = useState<Job | null>(null),
    [saved, setSaved] = useState(""),
    [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  const pending = useRef(false),
    attempt = useRef<{ signature: string; key: string } | null>(null);
  const availability = useQuery({
    queryKey: ["platform", "images", "status"],
    queryFn: ({ signal }) =>
      result(api.GET("/v3/editor/images/status", { signal })),
    refetchInterval: 30_000,
  });
  const history = useQuery({
    queryKey: ["platform", "images", "history", sku],
    enabled: !!sku,
    queryFn: ({ signal }) =>
      result(
        api.GET("/v3/editor/images/history", {
          params: { query: { sku_id: sku } },
          signal,
        }),
      ),
    refetchInterval: (query) =>
      query.state.data?.items.some((j) =>
        ["queued", "running"].includes(j.status),
      )
        ? 2000
        : false,
  });
  const library = useQuery({
    queryKey: ["platform", "editor", sku],
    enabled: !!sku && writable && (mode === "edit" || keepLogo),
    queryFn: ({ signal }) =>
      result(
        api.GET("/v3/editor/workspace/{sku_id}", {
          params: { path: { sku_id: sku } },
          signal,
        }),
      ),
  });
  const job = useQuery({
    queryKey: ["platform", "images", "job", selected?.id],
    enabled: !!selected && ["queued", "running"].includes(selected.status),
    queryFn: async ({ signal }) => {
      const value = await result(
        api.GET("/v3/editor/images/{job_id}", {
          params: { path: { job_id: selected!.id } },
          signal,
        }),
      );
      if (!("message" in value)) throw Error(t.error);
      return value;
    },
    refetchInterval: (q) =>
      q.state.data && ["done", "failed"].includes(q.state.data.status)
        ? false
        : 1500,
  });
  const current = job.data ?? selected;
  if (current && ["queued", "running"].includes(current.status)) jobStart(current.id);
  const running =
    (!!current && ["queued", "running"].includes(current.status)) ||
    !!history.data?.items.some((item) =>
      ["queued", "running"].includes(item.status),
    );
  const sources = library.data?.assets ?? [],
    page = Number(cursor ?? 0);
  async function generate() {
    if (!writable || pending.current || running) return;
    pending.current = true;
    setBusy(true);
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
      setSelected(value);
      setSaved("");
      await history.refetch();
    } catch (err) {
      setError(err instanceof Error ? err.message : t.error);
    } finally {
      pending.current = false;
      setBusy(false);
    }
  }
  async function save() {
    if (!current || pending.current) return;
    pending.current = true;
    setBusy(true);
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
      ]);
    } catch (err) {
      setError(err instanceof Error ? err.message : t.error);
    } finally {
      pending.current = false;
      setBusy(false);
    }
  }
  async function upload(file: File) {
    if (pending.current) return;
    pending.current = true;
    setBusy(true);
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
      setCursor(undefined);
      setPrevious([]);
      await library.refetch();
    } catch (err) {
      setError(err instanceof Error ? err.message : t.error);
    } finally {
      pending.current = false;
      setBusy(false);
    }
  }
  return (
    <section className="images-section">
      <PageHeader title={t.title} subtitle={t.subtitle} />
      {!sku ? (
        <p role="status">{t.choose}</p>
      ) : (
        <>
          {!writable && <p role="status">{t.readonly}</p>}
          {writable && (
            <div className="images-workspace">
              <section className="photo-library" aria-label={t.create}>
                <div
                  className="photo-toolbar"
                  role="group"
                  aria-label={t.title}
                >
                  <Button
                    aria-pressed={mode === "create"}
                    onClick={() => setMode("create")}
                  >
                    {t.create}
                  </Button>
                  <Button
                    aria-pressed={mode === "edit"}
                    onClick={() => setMode("edit")}
                  >
                    {t.edit}
                  </Button>
                </div>
                <label className="images-field">
                  {t.prompt}
                  <textarea
                    aria-label={t.prompt}
                    value={prompt}
                    maxLength={1600}
                    onChange={(e) => setPrompt(e.target.value)}
                    aria-describedby="images-prompt-hint"
                  />
                </label>
                <p id="images-prompt-hint" className="muted">
                  {t.promptHint}
                </p>
                <div className="photo-toolbar">
                  {t.suggestions.map((suggestion) => (
                    <Button
                      key={suggestion}
                      className="images-suggestion"
                      onClick={() => setPrompt(suggestion)}
                    >
                      {suggestion}
                    </Button>
                  ))}
                </div>
                <label className="images-field">
                  {t.kind}
                  <select
                    aria-label={t.kind}
                    value={kind}
                    onChange={(e) =>
                      setKind(e.target.value as Request["card_kind"])
                    }
                  >
                    {Object.entries(t.kinds).map(([value, label]) => (
                      <option key={value} value={value}>
                        {label}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="images-checkbox">
                  <input
                    type="checkbox"
                    checked={keepLogo}
                    onChange={(e) => setKeepLogo(e.target.checked)}
                  />
                  {t.logo}
                </label>
                {keepLogo && <p className="muted">{t.logoHint}</p>}
                {(mode === "edit" || keepLogo) && (
                  <section className="images-section" aria-label={t.source}>
                    <h2>{t.source}</h2>
                    <p>{t.sourceHint}</p>
                    {library.isPending && <Skeleton rows={2} />}
                    {library.error && (
                      <p role="alert">{library.error.message}</p>
                    )}
                    {library.data && !sources.length && <p>{t.emptySource}</p>}
                    <div className="photo-gallery">
                      {sources.slice(page * 8, page * 8 + 8).map((asset) => (
                        <button
                          type="button"
                          className="photo-thumbnail"
                          key={asset.id}
                          aria-label={t.selected + asset.name}
                          aria-pressed={source === asset.id}
                          onClick={() => setSource(asset.id)}
                        >
                          <img src={asset.image_url} alt="" />
                          <strong title={asset.name}>{asset.name}</strong>
                        </button>
                      ))}
                    </div>
                    {sources.length > 8 && (
                      <div className="photo-toolbar">
                        <Button
                          disabled={!previous.length}
                          onClick={() => {
                            setCursor(previous.at(-1));
                            setPrevious((p) => p.slice(0, -1));
                          }}
                        >
                          {t.previous}
                        </Button>
                        <Button
                          disabled={(page + 1) * 8 >= sources.length}
                          onClick={() => {
                            setPrevious((p) => [...p, cursor]);
                            setCursor(String(page + 1));
                          }}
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
                )}
                {availability.isPending && <Skeleton rows={1} />}
                {availability.error && (
                  <p role="alert">
                    {t.unavailable}
                    <Button onClick={() => void availability.refetch()}>
                      {t.retry}
                    </Button>
                  </p>
                )}
                {availability.data?.reason && (
                  <p role="status">
                    {availability.data.reason}
                    <Button onClick={() => void availability.refetch()}>
                      {t.retry}
                    </Button>
                  </p>
                )}
                <Button
                  variant="primary"
                  busy={busy || running}
                  disabled={
                    !availability.data?.runner_ready ||
                    busy ||
                    running ||
                    prompt.trim().length < 3 ||
                    ((mode === "edit" || keepLogo) && !source)
                  }
                  onClick={() => void generate()}
                >
                  {busy ? t.busy : t.generate}
                </Button>
              </section>
              <section className="photo-preview" aria-label={t.result}>
                <h2>{t.result}</h2>
                {current ? (
                  <>
                    {["queued", "running", "failed"].includes(current.status) ? (
                      <AiProgress
                        phase={aiPhase(current.status)}
                        since={jobStart(current.id)}
                        detail={current.message}
                        error={current.error || current.message}
                        expected={u22.ai.typicalImages}
                        onRetry={writable ? () => void generate() : undefined}
                      />
                    ) : (
                      <p role="status">{current.message}</p>
                    )}
                    {current.error && current.status !== "failed" && <p role="alert">{current.error}</p>}
                    {current.image_url && (
                      <img src={current.image_url} alt={t.result} />
                    )}
                    {current.status === "done" && (
                      <div className="photo-toolbar">
                        <Button
                          disabled={busy || saved === current.asset_id}
                          onClick={() => void save()}
                        >
                          {saved === current.asset_id ? t.saved : t.save}
                        </Button>
                        <Button
                          onClick={() =>
                            go(photoHref(sku, current.asset_id ?? ""))
                          }
                        >
                          {t.photo}
                        </Button>
                      </div>
                    )}
                    {!running && (
                      <Button
                        disabled={busy}
                        onClick={() => {
                          attempt.current = null;
                          setSelected(null);
                          setSaved("");
                        }}
                      >
                        {t.variant}
                      </Button>
                    )}
                  </>
                ) : (
                  <p>{t.promptHint}</p>
                )}
                {job.error && (
                  <p role="alert">
                    {job.error.message}
                    <Button onClick={() => void job.refetch()}>
                      {t.retry}
                    </Button>
                  </p>
                )}
                {error && <p role="alert">{error}</p>}
              </section>
            </div>
          )}
          <section className="images-section" aria-label={t.history}>
            <div className="photo-toolbar">
              <h2>{t.history}</h2>
              <Button onClick={() => void history.refetch()}>
                {t.refresh}
              </Button>
            </div>
            {history.isPending && <Skeleton rows={2} />}
            {history.error && <p role="alert">{history.error.message}</p>}
            {history.data?.reason && <p>{history.data.reason}</p>}
            <div className="images-history">
              {history.data?.items.map((item) => (
                <article
                  className="photo-preview"
                  key={`${item.id}:${item.asset_id}`}
                >
                  {item.image_url && (
                    <img src={item.image_url} alt={item.message} />
                  )}
                  <p>{item.message}</p>
                  {item.error && <p role="alert">{item.error}</p>}
                  {writable && (
                    <Button
                      onClick={() => {
                        setSelected(item);
                        setSaved("");
                      }}
                    >
                      {item.status === "done" ? t.result : t.retry}
                    </Button>
                  )}
                </article>
              ))}
            </div>
          </section>
        </>
      )}
    </section>
  );
}
/** The image status has no start time: remember when this browser first saw the job (survives tab switches). */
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
