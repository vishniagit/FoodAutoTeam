import { Package } from "lucide-react";
import { useState } from "react";
import { p3 as t } from "../../i18n/p3";
/** P1 thumbnail geometry with an API-only source and no fixture fallback. */
export function ProductThumb({
  photo,
  name,
}: {
  photo: string | null;
  name: string;
}) {
  const [failed, setFailed] = useState<string | null>(null);
  const src = photo === failed ? null : photo;
  return (
    <span
      role="img"
      aria-label={src ? name : `${name}: ${t.noPhoto}`}
      className="product-thumb art-0"
    >
      {src ? (
        <img
          src={src}
          alt=""
          aria-hidden="true"
          loading="lazy"
          decoding="async"
          onError={() => setFailed(photo)}
        />
      ) : (
        <span className="photo-placeholder" title={t.noPhoto}>
          <Package size={16} />
        </span>
      )}
    </span>
  );
}
