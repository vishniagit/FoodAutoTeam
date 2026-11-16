import { useCallback, useEffect, useRef, useState } from "react";
import { useBlocker } from "@tanstack/react-router";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import * as Dialog from "@radix-ui/react-dialog";
import { ArrowLeft, Maximize2, PanelRight, X } from "lucide-react";
import { api } from "../../api/client";
import type { components } from "../../api/schema";
import { result, type Me } from "../../shell/model";
import { useScreenParams, useDrillDown } from "../../experience/Navigation";
import { useScreenActive } from "../../experience/address";
import { Button, Input, PageHeader, Skeleton } from "../../ui/primitives";
import { SearchSelect } from "../../ui/SearchSelect";
import { photoCopy as t } from "./photo-copy";
import {
  isEditorMessage,
  normalizePhoto,
  PHOTOCRAFT_CHANNEL,
  photoHref,
} from "./photo-image";

type Asset = components["schemas"]["Asset"];
type Photo = Awaited<ReturnType<typeof normalizePhoto>> & {
  name: string;
  rights: string;
};
const accept = "image/png,image/jpeg,image/webp";

export default function PhotoEditor({ me }: { me: Me }) {
  const params = useScreenParams(),
    go = useDrillDown(),
    active = useScreenActive();
  const sku = params.get("sku") ?? "",
    requestedAsset = params.get("asset") ?? "";
  const canRead = me.permissions.includes("design.read"),
    writable = me.permissions.includes("design.write");
  const client = useQueryClient();
  const [search, setSearch] = useState(""),
    [cursor, setCursor] = useState<string | undefined>(),
    [previous, setPrevious] = useState<(string | undefined)[]>([]);
  const [selection, setSelection] = useState<Asset | Photo | null>(null);
  const [source, setSource] = useState<Photo | null>(null),
    [output, setOutput] = useState<Photo | null>(null);
  const [documentId, setDocumentId] = useState(""),
    [ready, setReady] = useState(false),
    [delivered, setDelivered] = useState(false),
    [slow, setSlow] = useState(false);
  const [drawer, setDrawer] = useState<"source" | "result" | null>(null),
    [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  const [name, setName] = useState(""),
    [rights, setRights] = useState(""),
    [saved, setSaved] = useState<string | null>(null);
  const frame = useRef<HTMLIFrameElement>(null),
    viewport = useRef<HTMLDivElement>(null),
    stage = useRef<HTMLDivElement>(null),
    drawerRef = useRef<HTMLElement>(null);
  const version = useRef(0),
    pending = useRef(false);
  const dirty = !!source && !saved && active;
  useBlocker({
    shouldBlockFn: () => !window.confirm(t.leave),
    disabled: !dirty,
    enableBeforeUnload: dirty,
  });
  useEffect(
    () => () => {
      version.current++;
    },
    [],
  );
  useEffect(() => {
    if (drawer) drawerRef.current?.focus();
  }, [drawer]);

  const installed = useQuery({
    queryKey: ["photocraft-installed"],
    staleTime: 60_000,
    retry: false,
    queryFn: async () => {
      const response = await fetch("/vendor/photocraft/availability.json", {
        cache: "no-store",
      });
      if (!response.ok) return false;
      try {
        return (await response.json()).available === true;
      } catch {
        return false;
      }
    },
  });
  const products = useQuery({
    queryKey: ["platform", "photo", "products", search],
    enabled: me.permissions.includes("catalog.read"),
    queryFn: ({ signal }) =>
      result(
        api.GET("/v3/products/catalog/choices", {
          params: { query: { q: search } },
          signal,
        }),
      ),
    staleTime: 60_000,
  });
  const product = useQuery({
    queryKey: ["platform", "photo", "product", sku],
    enabled: !!sku,
    queryFn: ({ signal }) =>
      result(
        api.GET("/v3/factory/products/{sku}", {
          params: { path: { sku } },
          signal,
        }),
      ),
    staleTime: 60_000,
  });
  const library = useQuery({
    queryKey: ["platform", "design", sku, cursor],
    enabled: canRead && !!sku,
    queryFn: ({ signal }) =>
      result(
        api.GET("/v3/design/assets", {
          params: { query: { sku_id: sku, limit: 8, cursor } },
          signal,
        }),
      ),
    staleTime: 0,
  });

  const start = useCallback((photo: Photo) => {
    version.current++;
    setSource(photo);
    setOutput(null);
    setSaved(null);
    setReady(false);
    setDelivered(false);
    setSlow(false);
    setDocumentId(crypto.randomUUID());
    setName((photo.name.replace(/\.[^.]+$/, "") + t.revision).slice(0, 200));
    setRights(photo.rights);
    setDrawer(null);
    setError("");
  }, []);

  const openAsset = useCallback(
    async (identity: string, signal?: AbortSignal) => {
      const asset = await result(
        api.GET("/v3/design/assets/{asset_id}", {
          params: { path: { asset_id: identity } },
          signal,
        }),
      );
      if (asset.sku_id !== sku) throw Error(t.wrongSku);
      const blob = await result(
        api.GET("/v3/design/assets/{asset_id}/image", {
          params: { path: { asset_id: identity } },
          parseAs: "blob",
          signal,
        }),
      );
      const photo = await normalizePhoto(blob);
      if (!signal?.aborted)
        start({ ...photo, name: asset.name, rights: asset.rights ?? "" });
    },
    [sku, start],
  );

  useEffect(() => {
    if (!requestedAsset || !sku || !canRead || !installed.data) return;
    const controller = new AbortController();
    void (async () => {
      try {
        await openAsset(requestedAsset, controller.signal);
      } catch (error) {
        if (!controller.signal.aborted)
          setError(error instanceof Error ? error.message : t.error);
      }
    })();
    return () => controller.abort();
  }, [requestedAsset, sku, canRead, installed.data, openAsset]);

  useEffect(() => {
    if (!source || ready) return;
    const timer = window.setTimeout(() => setSlow(true), 45_000);
    return () => clearTimeout(timer);
  }, [source, ready, documentId]);

  const acceptOutput = useCallback(async (blob: Blob) => {
    const current = ++version.current;
    try {
      const photo = await normalizePhoto(blob);
      if (version.current !== current) return;
      setOutput({ ...photo, name: t.result, rights: "" });
      setSaved(null);
      setDrawer("result");
      setError("");
    } catch (error) {
      if (version.current === current)
        setError(error instanceof Error ? error.message : t.error);
    }
  }, []);
  useEffect(() => {
    if (!source || !active) return;
    const receive = (event: MessageEvent) => {
      if (
        !isEditorMessage(
          event,
          frame.current?.contentWindow ?? null,
          location.origin,
          documentId,
        )
      )
        return;
      const value = event.data;
      if (value.type === "ready") {
        setReady(true);
        setSlow(false);
        const bytes = source.bytes.slice(0);
        frame.current?.contentWindow?.postMessage(
          { channel: PHOTOCRAFT_CHANNEL, type: "open", documentId, bytes },
          location.origin,
          [bytes],
        );
      } else if (value.type === "delivered") setDelivered(true);
      else if (value.type === "export-error")
        setError(value.message?.slice(0, 1000) || t.exportError);
      else if (value.type === "export")
        void acceptOutput(new Blob([value.bytes], { type: value.mime }));
    };
    window.addEventListener("message", receive);
    return () => window.removeEventListener("message", receive);
  }, [source, documentId, active, acceptOutput]);

  async function upload(file: File) {
    if (pending.current || !sku) return;
    pending.current = true;
    setBusy(true);
    setError("");
    const token = version.current;
    try {
      const photo = await normalizePhoto(file);
      if (token === version.current)
        setSelection({ ...photo, name: file.name, rights: "" });
    } catch (error) {
      if (token === version.current)
        setError(error instanceof Error ? error.message : t.error);
    } finally {
      pending.current = false;
      setBusy(false);
    }
  }
  function close() {
    if (busy || (dirty && !window.confirm(t.leave))) return;
    version.current++;
    setSource(null);
    setOutput(null);
    setSaved(null);
    setSelection(null);
    setDrawer(null);
  }
  async function save() {
    if (!output || !writable || pending.current || saved) return;
    pending.current = true;
    setBusy(true);
    setError("");
    const token = version.current;
    try {
      const asset = await result(
        api.POST("/v3/design/assets", {
          body: {
            sku_id: sku,
            name: name.trim(),
            rights: rights.trim(),
            png: output.png,
          },
        }),
      );
      if (token === version.current) setSaved(asset.id);
      await Promise.all([
        client.invalidateQueries({ queryKey: ["platform", "design", sku] }),
        client.invalidateQueries({ queryKey: ["platform", "editor", sku] }),
        client.invalidateQueries({
          queryKey: ["platform", "editor", "media", sku],
        }),
      ]);
    } catch (error) {
      if (token === version.current)
        setError(error instanceof Error ? error.message : t.error);
    } finally {
      pending.current = false;
      setBusy(false);
    }
  }
  if (installed.isPending) return <Skeleton rows={3} />;
  if (!installed.data)
    return (
      <section className="photo-unavailable">
        <PageHeader title={t.missing} subtitle={t.admin} />
        <Button onClick={() => void installed.refetch()}>{t.retry}</Button>
      </section>
    );
  const preview =
    selection && ("png" in selection ? selection.png : selection.image_url);
  return (
    <section className="photo-section">
      <PageHeader title={t.title} subtitle={t.subtitle} />
      {!canRead && <p>{t.forbidden}</p>}
      {!writable && <p>{t.readonly}</p>}
      {error && <p role="alert">{error}</p>}
      {(products.error || product.error) && (
        <p role="alert">{(products.error || product.error)?.message}</p>
      )}
      <SearchSelect
        label={t.product}
        value={sku}
        search={search}
        onSearch={setSearch}
        onChange={(id) => go(photoHref(id))}
        options={[
          ...(products.data?.items ?? []),
          ...(product.data && !products.data?.items.some((p) => p.id === sku)
            ? [product.data]
            : []),
        ].map((p) => ({ value: p.id, label: `${p.code} · ${p.name}` }))}
      />
      <p className="muted">{t.choose}</p>
      <div className="photo-preparation">
        <section className="photo-library" aria-label={t.library}>
          <div className="photo-toolbar">
            <h2>{t.library}</h2>
            <Button disabled={!sku} onClick={() => void library.refetch()}>
              {t.refresh}
            </Button>
          </div>
          <Input
            type="file"
            label={t.upload}
            accept={accept}
            hint={t.uploadHint}
            disabled={!sku || busy}
            onChange={(e) => {
              const file = e.target.files?.[0];
              if (file) void upload(file);
              e.target.value = "";
            }}
          />
          {busy && <p role="status">{t.busy}</p>}
          {library.error && (
            <p role="alert">
              {library.error.message}
              <Button onClick={() => void library.refetch()}>{t.retry}</Button>
            </p>
          )}
          {sku && canRead && library.isPending && <Skeleton rows={3} />}
          {library.data?.items.length === 0 && <p>{t.empty}</p>}
          <div className="photo-gallery">
            {library.data?.items.map((asset) => (
              <button
                className="photo-thumbnail"
                key={asset.id}
                type="button"
                aria-label={t.selected + asset.name}
                aria-pressed={
                  !!selection && "id" in selection && selection.id === asset.id
                }
                onClick={() => setSelection(asset)}
                disabled={busy}
              >
                <img src={asset.image_url} alt="" />
                <strong title={asset.name}>{asset.name}</strong>
                <span>
                  {asset.width} × {asset.height}
                </span>
              </button>
            ))}
          </div>
          {(previous.length > 0 || library.data?.has_more) && (
            <nav className="photo-toolbar" aria-label={t.library}>
              <Button
                disabled={!previous.length || busy}
                onClick={() => {
                  setCursor(previous.at(-1));
                  setPrevious((p) => p.slice(0, -1));
                }}
              >
                {t.previous}
              </Button>
              <Button
                disabled={!library.data?.next_cursor || busy}
                onClick={() => {
                  setPrevious((p) => [...p, cursor]);
                  setCursor(library.data?.next_cursor ?? undefined);
                }}
              >
                {t.next}
              </Button>
            </nav>
          )}
        </section>
        <section className="photo-preview" aria-label={t.preview}>
          <h2>{t.preview}</h2>
          {preview ? (
            <>
              <img src={preview} alt={t.sourceAlt} />
              <p>{selection?.name}</p>
            </>
          ) : (
            <p>{t.choose}</p>
          )}
          <Button
            variant="primary"
            disabled={!selection || busy}
            onClick={() => {
              if (!selection) return;
              if ("png" in selection) start(selection);
              else if (selection.id !== requestedAsset)
                go(photoHref(sku, selection.id));
              else {
                setBusy(true);
                void openAsset(selection.id)
                  .catch((error) =>
                    setError(error instanceof Error ? error.message : t.error),
                  )
                  .finally(() => setBusy(false));
              }
            }}
          >
            {t.open}
          </Button>
          <p className="muted">{t.immutable}</p>
        </section>
      </div>
      <Dialog.Root
        open={!!source && active}
        onOpenChange={(open) => {
          if (!open) close();
        }}
      >
        <Dialog.Portal>
          <Dialog.Overlay className="photo-overlay" />
          <Dialog.Content
            className="photo-focus"
            aria-describedby={undefined}
            onEscapeKeyDown={(e) => {
              if (drawer) {
                e.preventDefault();
                setDrawer(null);
              }
            }}
          >
            <Dialog.Title className="sr-only">{t.frame}</Dialog.Title>
            <div ref={stage} className="photo-stage">
              <div className="photo-toolbar">
                <Button onClick={close} disabled={busy} aria-label={t.close}>
                  <ArrowLeft size={16} />
                </Button>
                <strong className="photo-document" title={source?.name}>
                  {source?.name}
                </strong>
                <Button
                  aria-pressed={drawer === "source"}
                  onClick={() =>
                    setDrawer((d) => (d === "source" ? null : "source"))
                  }
                >
                  {t.source}
                </Button>
                <Button
                  aria-pressed={drawer === "result"}
                  onClick={() =>
                    setDrawer((d) => (d === "result" ? null : "result"))
                  }
                >
                  <PanelRight size={16} />
                  {t.result}
                </Button>
                <Button
                  aria-label={t.fullscreen}
                  onClick={() => {
                    if (!stage.current?.requestFullscreen)
                      setError(t.fullscreenError);
                    else
                      void stage.current
                        .requestFullscreen()
                        .catch(() => setError(t.fullscreenError));
                  }}
                >
                  <Maximize2 size={16} />
                </Button>
              </div>
              {error && (
                <p role="alert" className="photo-notice">
                  {error}
                </p>
              )}
              <div
                className="photo-canvas-viewport"
                ref={viewport}
                tabIndex={0}
                role="region"
                aria-label={t.pan}
              >
                {source && (
                  <iframe
                    key={documentId}
                    ref={frame}
                    title={t.frame}
                    src="/vendor/photocraft/index.html"
                    allow="fullscreen; clipboard-read; clipboard-write"
                    allowFullScreen
                    onLoad={() => {
                      // PhotoCraft has no change API. Treat subsequent native input as a
                      // possible edit and require a fresh export before saving again.
                      const doc = frame.current?.contentDocument;
                      const changed = () => {
                        version.current++;
                        setSaved(null);
                        setOutput(null);
                      };
                      doc?.addEventListener("pointerdown", changed);
                      doc?.addEventListener("keydown", changed);
                    }}
                  />
                )}
              </div>
              <label className="photo-pan">
                <span>{t.pan}</span>
                <input
                  type="range"
                  min="0"
                  max="100"
                  defaultValue="0"
                  onChange={(e) => {
                    const area = viewport.current;
                    if (area)
                      area.scrollLeft =
                        ((area.scrollWidth - area.clientWidth) *
                          Number(e.target.value)) /
                        100;
                  }}
                />
              </label>
              <div className="photo-status" role="status">
                <span>{ready ? t.ready : t.loading}</span>
                <span>{delivered ? t.delivered : t.busy}</span>
                <span className="photo-rotate">{t.rotate}</span>
              </div>
              {slow && (
                <div className="photo-notice" role="alert">
                  {t.slow}
                  <Button
                    onClick={() => {
                      version.current++;
                      setReady(false);
                      setDelivered(false);
                      setSlow(false);
                      setDocumentId(crypto.randomUUID());
                    }}
                  >
                    {t.restart}
                  </Button>
                </div>
              )}
              {drawer && (
                <aside
                  className="photo-drawer"
                  ref={drawerRef}
                  tabIndex={-1}
                  aria-label={drawer === "source" ? t.source : t.result}
                >
                  <div className="photo-toolbar">
                    <h2>{drawer === "source" ? t.source : t.result}</h2>
                    <Button
                      aria-label={t.drawerClose}
                      onClick={() => setDrawer(null)}
                    >
                      <X size={16} />
                    </Button>
                  </div>
                  {drawer === "source" ? (
                    <>
                      <img src={source?.png} alt={t.sourceAlt} />
                      <p>{source?.name}</p>
                      <p>
                        {source?.width} × {source?.height}
                      </p>
                      <p className="muted">{t.immutable}</p>
                    </>
                  ) : (
                    <>
                      {output ? (
                        <>
                          <img src={output.png} alt={t.resultAlt} />
                          <p role="status">{saved ? t.savedHint : t.updated}</p>
                        </>
                      ) : (
                        <p>{t.exportHint}</p>
                      )}
                      <Input
                        type="file"
                        label={t.manual}
                        accept={accept}
                        disabled={busy}
                        onChange={(e) => {
                          const file = e.target.files?.[0];
                          if (file) void acceptOutput(file);
                          e.target.value = "";
                        }}
                      />
                      <Input
                        label={t.name}
                        value={name}
                        maxLength={200}
                        disabled={busy}
                        onChange={(e) => {
                          setName(e.target.value);
                          setSaved(null);
                        }}
                      />
                      <label className="field">
                        <span>{t.rights}</span>
                        <textarea
                          aria-label={t.rights}
                          value={rights}
                          maxLength={2000}
                          placeholder={t.rightsHint}
                          disabled={busy}
                          onChange={(e) => {
                            setRights(e.target.value);
                            setSaved(null);
                          }}
                        />
                      </label>
                      {!writable && <p>{t.readonly}</p>}
                      <Button
                        variant="primary"
                        disabled={
                          !writable ||
                          !output ||
                          busy ||
                          !!saved ||
                          name.trim().length < 2 ||
                          rights.trim().length < 3
                        }
                        onClick={() => void save()}
                      >
                        {saved ? t.saved : t.save}
                      </Button>
                      {saved && (
                        <Button
                          onClick={() =>
                            go(`/products/${encodeURIComponent(sku)}?tab=media`)
                          }
                        >
                          {t.libraryLink}
                        </Button>
                      )}
                      <p className="muted">{t.immutable}</p>
                    </>
                  )}
                </aside>
              )}
            </div>
          </Dialog.Content>
        </Dialog.Portal>
      </Dialog.Root>
    </section>
  );
}
