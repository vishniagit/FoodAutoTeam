import { lazyWithRetry as lazy } from "../../ui/lazyWithRetry";
import { Suspense, useState, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { result } from "../../shell/model";
import { SearchSelect } from "../../ui/SearchSelect";
import { imagesCopy, imagesHref } from "./images-copy";
import { useScreenParams, useDrillDown } from "../../experience/Navigation";
import { Button, Skeleton } from "../../ui/primitives";
import type { Me } from "../../shell/model";
import { photoCopy as t } from "./photo-copy";
import { photoHref } from "./photo-image";
import "./photo.css";
const Layout = lazy(() => import("./Editor"));
const PhotoEditor = lazy(() => import("./PhotoEditor"));
const Images = lazy(() => import("./Images"));
export default function EditorModes({
  me,
  action,
}: {
  me: Me;
  action?: ReactNode;
}) {
  const params = useScreenParams(),
    go = useDrillDown();
  const requestedMode = params.get("mode");
  const mode =
    requestedMode === "photo" ||
    requestedMode === "images" ||
    requestedMode === "layout"
      ? requestedMode
      : params.has("project") || params.has("template") || params.has("return")
        ? "layout"
        : "images";
  const sku = params.get("sku") ?? "";
  const [search, setSearch] = useState("");
  const products = useQuery({
    queryKey: ["platform", "editor", "choices", search],
    enabled: mode !== "images",
    queryFn: ({ signal }) =>
      result(
        api.GET("/v3/editor/products", {
          params: { query: { q: search, limit: 100 } },
          signal,
        }),
      ),
    staleTime: 60_000,
  });
  const product = useQuery({
    queryKey: ["platform", "factory", "product", sku],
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
  const href = (nextMode: string, id = sku) =>
    `/editor?${new URLSearchParams({ mode: nextMode, ...(id ? { sku: id } : {}) })}`;
  const changeProduct = (id: string) => go(href(mode, id));
  return (
    <div className="photo-section">
      <div className="editor-modes-bar">
      <div className="photo-modes" role="group" aria-label={t.title}>
        <Button
          aria-pressed={mode === "images"}
          variant={mode === "images" ? "primary" : "secondary"}
          onClick={() => go(imagesHref(sku))}
        >
          {imagesCopy.title}
        </Button>
        <Button
          aria-pressed={mode === "layout"}
          variant={mode === "layout" ? "primary" : "secondary"}
          onClick={() => go(href("layout"))}
        >
          {t.layout}
        </Button>
        <Button
          aria-pressed={mode === "photo"}
          variant={mode === "photo" ? "primary" : "secondary"}
          onClick={() => go(photoHref(sku))}
        >
          {t.photo}
        </Button>
      </div>
      {/* E26: «Изображения» picks the product from its own grid; the dropdown serves the other modes. */}
      {mode !== "images" && (mode !== "photo" || !!sku) && (
      <div className="editor-product-picker">
      <SearchSelect
        label={imagesCopy.product}
        value={sku}
        search={search}
        onSearch={setSearch}
        onChange={changeProduct}
        options={[
          ...(products.data?.items ?? []),
          ...(product.data && !products.data?.items.some((p) => p.id === sku)
            ? [product.data]
            : []),
        ].map((p) => ({ value: p.id, label: `${p.code} · ${p.name}` }))}
      />
      </div>
      )}
      </div>
      {(products.error || product.error) && (
        <p role="alert">{(products.error || product.error)?.message}</p>
      )}
      <Suspense fallback={<Skeleton rows={4} />}>
        {mode === "images" ? (
          <Images key={sku} me={me} sku={sku} />
        ) : mode === "photo" ? (
          <PhotoEditor key={sku} me={me} />
        ) : (
          <Layout
            key={sku}
            me={me}
            action={action}
            sku={sku}
            onSkuChange={changeProduct}
          />
        )}
      </Suspense>
    </div>
  );
}
