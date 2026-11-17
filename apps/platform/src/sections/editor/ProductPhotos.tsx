import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { result } from "../../shell/model";
import { useDrillDown } from "../../experience/Navigation";
import { Button, Skeleton } from "../../ui/primitives";
import { photoCopy as t } from "./photo-copy";
import { photoHref } from "./photo-image";
import { imagesCopy, imagesHref } from "./images-copy";
import "./photo.css";
export default function ProductPhotos({ sku }: { sku: string }) {
  const go = useDrillDown();
  const [cursor, setCursor] = useState<string | undefined>(),
    [previous, setPrevious] = useState<(string | undefined)[]>([]);
  const query = useQuery({
    queryKey: ["platform", "design", sku, cursor],
    queryFn: ({ signal }) =>
      result(
        api.GET("/v3/design/assets", {
          params: { query: { sku_id: sku, cursor, limit: 8 } },
          signal,
        }),
      ),
    staleTime: 0,
  });
  return (
    <section className="photo-section" aria-label={t.library}>
      <div className="photo-toolbar">
        <h2>{t.library}</h2>
        <Button onClick={() => go(imagesHref(sku))}>{imagesCopy.title}</Button>
        <Button onClick={() => go(photoHref(sku))}>{t.open}</Button>
      </div>
      {query.isPending && <Skeleton rows={3} />}
      {query.error && (
        <p role="alert">
          {query.error.message}
          <Button onClick={() => void query.refetch()}>{t.retry}</Button>
        </p>
      )}
      {query.data?.items.length === 0 && <p>{t.empty}</p>}
      <div className="photo-gallery">
        {query.data?.items.map((asset) => (
          <article className="photo-preview" key={asset.id}>
            <img src={asset.image_url} alt={asset.name} />
            <strong>{asset.name}</strong>
            <Button onClick={() => go(photoHref(sku, asset.id))}>
              {t.edit}
            </Button>
          </article>
        ))}
      </div>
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
          disabled={!query.data?.next_cursor}
          onClick={() => {
            setPrevious((p) => [...p, cursor]);
            setCursor(query.data?.next_cursor ?? undefined);
          }}
        >
          {t.next}
        </Button>
      </div>
    </section>
  );
}
