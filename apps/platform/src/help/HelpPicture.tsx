import { useState } from "react";
import { Dialog } from "../ui/overlays";
import { pictureSize, type Shot } from "./article";
import "./picture.css";

export function HelpPicture({ shot }: { shot: Shot }) {
  const [open, setOpen] = useState(false);
  const size = pictureSize(shot.id);
  if (!size) return null;
  const phone = shot.mobile ? pictureSize(shot.id + "-m") : undefined;
  const picture = (loading?: "lazy") => (
    <picture>
      {phone && (
        <source
          media="(max-width: 480px)"
          srcSet={`/help/${shot.id}-m.webp`}
          width={phone.w}
          height={phone.h}
        />
      )}
      <img
        src={`/help/${shot.id}.webp`}
        width={size.w}
        height={size.h}
        loading={loading}
        alt={shot.target}
      />
    </picture>
  );
  return (
    <figure className="p23-help-picture">
      <button
        className="p23-help-picture-trigger"
        type="button"
        aria-haspopup="dialog"
        onClick={(event) => {
          event.currentTarget.focus();
          setOpen(true);
        }}
      >
        {picture("lazy")}
      </button>
      <figcaption>{shot.caption}</figcaption>
      <Dialog
        open={open}
        onOpenChange={setOpen}
        title={shot.target}
        description={shot.caption}
      >
        <div
          className="p23-help-picture-full"
          tabIndex={0}
          role="region"
          aria-label={shot.target}
        >
          {picture()}
        </div>
      </Dialog>
    </figure>
  );
}
