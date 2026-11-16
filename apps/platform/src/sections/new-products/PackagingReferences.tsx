import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../api/client";
import { Button, Input } from "../../ui/primitives";
import { Failure, State, text } from "../../ui/Operations";
import Attachments from "../../ui/Attachments";
import { n11 as t } from "../../i18n/n11";
import { result } from "./request";
import { key } from "./forms";
import type { Me } from "../../shell/model";
export default function PackagingReferences({
  sku,
  me,
  selected,
  change,
  onFilesChanged,
}: {
  sku: string;
  me: Me;
  selected: string[];
  change: (ids: string[]) => void;
  onFilesChanged: () => void;
}) {
  const client = useQueryClient(),
    [rights, setRights] = useState("");
  const media = useQuery({
    queryKey: [...key, "packaging-media", sku],
    queryFn: () =>
      result(
        api.GET("/v3/editor/workspace/{sku_id}", {
          params: { path: { sku_id: sku } },
        }),
      ),
  });
  const files = useQuery({
    queryKey: [...key, "packaging-files", sku],
    enabled: me.permissions.includes("catalog.read"),
    queryFn: () =>
      result(
        api.GET("/v3/files/{object_type}/{object_id}", {
          params: { path: { object_type: "product", object_id: sku } },
        }),
      ),
  });
  const importing = useMutation({
    mutationFn: async (file: { id: string; file_name: string }) => {
      const blob = await result(
        api.GET("/v3/files/{attachment_id}/download", {
          params: { path: { attachment_id: file.id } },
          parseAs: "blob",
        }),
      );
      const image = await new Promise<string>((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(String(reader.result));
        reader.onerror = () => reject(reader.error);
        reader.readAsDataURL(blob);
      });
      return result(
        api.POST("/v3/editor/assets", {
          body: {
            sku_id: sku,
            name: file.file_name,
            rights: rights.trim(),
            image,
          },
        }),
      );
    },
    onSuccess: async (asset) => {
      change([...selected, asset.id]);
      await client.invalidateQueries({
        queryKey: [...key, "packaging-media", sku],
      });
    },
  });
  return (
    <div className="stack">
      <h4>{t.references}</h4>
      <State query={media} />
      <div className="n11-references">
        {media.data?.assets.map((asset) => (
          <Button
            key={asset.id}
            type="button"
            aria-pressed={selected.includes(asset.id)}
            disabled={
              !me.permissions.includes("design.write") ||
              (!selected.includes(asset.id) && selected.length >= 3)
            }
            onClick={() =>
              change(
                selected.includes(asset.id)
                  ? selected.filter((id) => id !== asset.id)
                  : [...selected, asset.id],
              )
            }
          >
            <img
              src={`/api/v3/editor/assets/${encodeURIComponent(asset.id)}/image`}
              alt=""
              loading="lazy"
            />
            {asset.name}
          </Button>
        ))}
      </div>
      {me.permissions.includes("catalog.read") && (
        <>
          <State query={files} />
          {!files.data?.attachments.some((f) =>
            f.mime_type.startsWith("image/"),
          ) && <p className="muted">{t.noReferences}</p>}
          {files.data?.attachments.some((f) =>
            f.mime_type.startsWith("image/"),
          ) && (
            <>
              <Input
                label={t.referenceRights}
                value={rights}
                maxLength={2000}
                onChange={(e) => setRights(e.target.value)}
              />
              {files.data.attachments
                .filter((f) => f.mime_type.startsWith("image/"))
                .map((file) => (
                  <div className="row np-wrap" key={file.id}>
                    <span>{text(file.file_name)}</span>
                    <Button
                      type="button"
                      disabled={
                        !me.permissions.includes("design.write") ||
                        importing.isPending ||
                        selected.length >= 3 ||
                        rights.trim().length < 3
                      }
                      onClick={() => importing.mutate(file)}
                    >
                      {t.useReference}
                    </Button>
                  </div>
                ))}
            </>
          )}
          <details>
            <summary>{t.references}</summary>
            <Attachments
              objectType="product"
              objectId={sku}
              onChanged={() => {
                void client.invalidateQueries({ queryKey: key });
                onFilesChanged();
              }}
            />
          </details>
        </>
      )}
      <Failure error={importing.error} />
    </div>
  );
}
