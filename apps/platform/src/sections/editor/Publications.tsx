import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../api/client";
import { result } from "../../shell/model";
import { Badge, Button } from "../../ui/primitives";
import { Dialog } from "../../ui/overlays";
import { toast } from "sonner";
import { e } from "./copy";
import type { Asset } from "./model";

export default function Publications({
  sku,
  canRevoke,
}: {
  sku: string;
  canRevoke: boolean;
}) {
  const client = useQueryClient();
  const [selected, setSelected] = useState<Asset | null>(null);
  const [busy, setBusy] = useState(false);
  const exports = useQuery({
    queryKey: ["platform", "editor", sku, "exports"],
    queryFn: () =>
      result(
        api.GET("/v3/editor/media/{sku_id}", {
          params: { path: { sku_id: sku } },
        }),
      ),
    refetchInterval: 5000,
  });
  async function revoke() {
    if (!selected?.publication) return;
    setBusy(true);
    try {
      await result(
        api.POST("/v3/editor/publications/{publication_id}/revoke", {
          params: { path: { publication_id: selected.publication.id } },
          body: { confirmed: true },
        }),
      );
      await client.invalidateQueries({ queryKey: ["platform", "editor", sku] });
      setSelected(null);
      toast.success(e.revoked);
    } catch {
      toast.error(e.error);
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      {exports.isError && <p role="alert">{e.error}</p>}
      {exports.data && !exports.data.length && (
        <p className="small muted">{e.noExports}</p>
      )}
      <ul className="live-list p10c-exports" aria-label={e.exports}>
        {exports.data?.map((asset) => (
          <li key={asset.id}>
            <div className="stack">
              <span>{asset.name}</span>
              <Badge>
                {asset.publication?.status === "published"
                  ? e.published
                  : asset.publication?.status === "revoked"
                    ? e.revoked
                    : e.unpublished}
              </Badge>
              {asset.publication?.url && (
                <>
                  <a
                    href={asset.publication.url}
                    target="_blank"
                    rel="noreferrer"
                  >
                    {asset.publication.url}
                  </a>
                  <div className="inline">
                    <Button
                      onClick={() =>
                        void navigator.clipboard
                          .writeText(asset.publication!.url!)
                          .then(() => toast.success(e.copied))
                          .catch(() => toast.error(e.error))
                      }
                    >
                      {e.copyLink}
                    </Button>
                    {canRevoke && (
                      <Button onClick={() => setSelected(asset)}>
                        {e.revoke}
                      </Button>
                    )}
                  </div>
                </>
              )}
            </div>
          </li>
        ))}
      </ul>
      <Dialog
        open={!!selected}
        onOpenChange={(open) => {
          if (!open && !busy) setSelected(null);
        }}
        title={e.revokeTitle}
        description={e.revokeNotice}
      >
        <Button disabled={busy} onClick={() => void revoke()}>
          {e.revokeConfirm}
        </Button>
      </Dialog>
    </>
  );
}
