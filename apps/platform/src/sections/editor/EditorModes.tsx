import { lazyWithRetry as lazy } from "../../ui/lazyWithRetry";
import { Suspense, type ReactNode } from "react";
import { useScreenParams, useDrillDown } from "../../experience/Navigation";
import { Button, Skeleton } from "../../ui/primitives";
import type { Me } from "../../shell/model";
import { photoCopy as t } from "./photo-copy";
import { photoHref } from "./photo-image";
import "./photo.css";
const Layout = lazy(() => import("./Editor"));
const PhotoEditor = lazy(() => import("./PhotoEditor"));
export default function EditorModes({
  me,
  action,
}: {
  me: Me;
  action?: ReactNode;
}) {
  const params = useScreenParams(),
    go = useDrillDown();
  const photo = params.get("mode") === "photo",
    sku = params.get("sku") ?? "";
  const layout = `/editor?${new URLSearchParams(sku ? { sku } : {})}`;
  return (
    <div className="photo-section">
      <div className="photo-modes" role="group" aria-label={t.title}>
        <Button
          aria-pressed={!photo}
          variant={photo ? "secondary" : "primary"}
          onClick={() => go(layout)}
        >
          {t.layout}
        </Button>
        <Button
          aria-pressed={photo}
          variant={photo ? "primary" : "secondary"}
          onClick={() => go(photoHref(sku))}
        >
          {t.photo}
        </Button>
      </div>
      {!photo && !sku && (
        <Button className="photo-launch" onClick={() => go(photoHref())}>
          <strong>{t.title}</strong>
          <span>{t.subtitle}</span>
        </Button>
      )}
      <Suspense fallback={<Skeleton rows={4} />}>
        {photo ? <PhotoEditor me={me} /> : <Layout me={me} action={action} />}
      </Suspense>
    </div>
  );
}
