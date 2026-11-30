import { useState } from "react";
import { ImagePlus } from "lucide-react";
import { QueryState } from "../../shell/Screens";
import { Button } from "../../ui/primitives";
import { Photo } from "../products/shared";
import { date } from "../../lib/format";
import { f } from "./copy";
import { photoCopy } from '../editor/photo-copy';
import { photoHref } from '../editor/photo-image';
import { marketName, move, type Form, type Product } from "./model";
import { useFactoryWizard } from "./useFactoryWizard";

export function renderImagesStep({
  product,
  provider,
  step,
  form,
  exports,
  patch,
  hint,
}: Pick<ReturnType<typeof useFactoryWizard>,
  "product" | "provider" | "step" | "form" | "exports" | "patch" | "hint"
>) {
  return (
    step === 2 && (
      <>
        <div className="factory-photo-board">
          <Photo
            product={{
              name: product.name,
              photo_url: form.photos?.[0]?.url ?? product.photo_url,
            }}
            large
          />
          <div>
            <ImagePlus size={28} />
            <h3>{f.photos}</h3>
            <p>{f.media[provider]}</p>
            {form.photos?.some(
              (p) => !p.width || !p.height || !p.bytes,
            ) && <p className="small muted">{f.unknownPhoto}</p>}
            <Button asChild>
              <a
                href={`/editor?${new URLSearchParams({ sku: product.id, return: `/factory?${new URLSearchParams({ sku: product.id, step: "3" })}` })}`}
              >
                {f.editor}
              </a>
            </Button>
            <Button asChild><a href={photoHref(product.id)}>{photoCopy.open}</a></Button>
          </div>
        </div>
        <p className="small muted">{f.photoHint}</p>
        <PhotoOrder
          form={form}
          product={product}
          change={(photos) => patch({ photos })}
        />
        <section aria-label={f.exports} className="stack">
          <h3>{f.exports}</h3>
          <QueryState
            pending={exports.isPending}
            error={exports.error}
            retry={() => void exports.refetch()}
          />
          {exports.data?.length === 0 && (
            <p className="small muted">{f.noExports}</p>
          )}
          {exports.data?.map((asset) => (
            <div key={asset.id} className="p10-export">
              <Photo
                product={{
                  name: asset.name,
                  photo_url: asset.image_url,
                }}
              />
              <div>
                <strong>{asset.name}</strong>
                <p className="small muted">
                  {asset.width} × {asset.height} px ·{" "}
                  {(asset.bytes / 1_000_000).toLocaleString("ru-RU", {
                    maximumFractionDigits: 2,
                  })}{" "}
                  {f.mb} ·{" "}
                  {asset.format
                    ? marketName(
                        asset.format.startsWith("ozon")
                          ? "ozon"
                          : asset.format,
                      )
                    : f.noData}{" "}
                  · {asset.encoding?.toUpperCase()} ·{" "}
                  {asset.created_at ? date(asset.created_at) : f.noData}
                </p>
              </div>
              <Button
                disabled={form.photos?.some(
                  (p) => p.url === asset.image_url,
                )}
                onClick={() =>
                  patch({
                    photos: [
                      ...(form.photos ?? []),
                      {
                        url: asset.image_url,
                        width: asset.width,
                        height: asset.height,
                        bytes: asset.bytes,
                      },
                    ],
                  })
                }
              >
                {f.addPhoto}
              </Button>
            </div>
          ))}
          {!!exports.data?.length && (
            <p className="p10-warning">
              {exports.data?.[0]?.publication_enabled
                ? f.publicationPending
                : f.publication}
            </p>
          )}
        </section>
        {hint("photos") && <p role="alert">{hint("photos")}</p>}
      </>
    )
  );
}

function PhotoOrder({
  form,
  product,
  change,
}: {
  form: Form;
  product: Product;
  change: (photos: Form["photos"]) => void;
}) {
  const [drag, setDrag] = useState<number | null>(null);
  const photos = form.photos ?? [];
  return (
    <div className="stack">
      <ol className="p10-photos">
        {photos.map((p, i) => (
          <li
            key={p.url}
            draggable
            onDragStart={() => setDrag(i)}
            onDragOver={(e) => e.preventDefault()}
            onDrop={(e) => {
              e.preventDefault();
              if (drag !== null) change(move(photos, drag, i));
              setDrag(null);
            }}
          >
            <Photo
              product={{ name: `${f.photo} ${i + 1}`, photo_url: p.url }}
            />
            <span>{i + 1}</span>
            <Button
              aria-label={`${f.earlier} ${i + 1}`}
              disabled={!i}
              onClick={() => change(move(photos, i, i - 1))}
            >
              ↑
            </Button>
            <Button
              aria-label={`${f.later} ${i + 1}`}
              disabled={i === photos.length - 1}
              onClick={() => change(move(photos, i, i + 1))}
            >
              ↓
            </Button>
            <Button
              aria-label={`${f.removePhoto} ${i + 1}`}
              onClick={() => change(photos.filter((_, index) => index !== i))}
            >
              ×
            </Button>
          </li>
        ))}
      </ol>
      {product.photos
        .filter((p) => !photos.some((photo) => photo.url === p.url))
        .map((p, i) => (
          <Button key={p.url} onClick={() => change([...photos, p])}>
            {f.addPhoto} {i + 1}
          </Button>
        ))}
    </div>
  );
}
