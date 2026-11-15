import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import { ApiError, result } from "../shell/model";
import { p22 as t } from "../i18n/p22";
import { Button } from "./primitives";
import { Dialog } from "./overlays";
import { Failure, State, failure } from "./Operations";
import "./attachments.css";

export type AttachmentFile = {
  id: string;
  file_name: string;
  mime_type: string;
  size: number;
  can_delete?: boolean;
};
const standard = {
  "application/pdf": [".pdf"],
  "image/png": [".png"],
  "image/jpeg": [".jpg", ".jpeg"],
  "text/plain": [".txt"],
};
export const chatFileTypes = {
  ...standard,
  "text/csv": [".csv"],
  "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": [
    ".xlsx",
  ],
  "application/vnd.openxmlformats-officedocument.wordprocessingml.document": [
    ".docx",
  ],
};
export function validFile(
  file: File,
  types: Record<string, string[]> = standard,
  limit = 5 * 1024 * 1024,
) {
  return (
    file.size > 0 &&
    file.size <= limit &&
    Object.entries(types).some(
      ([mime, extensions]) =>
        mime === file.type &&
        extensions.some((ext) => file.name.toLowerCase().endsWith(ext)),
    )
  );
}
export function encodedFile(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () => reject(new Error(t.uploadFailed));
    reader.onload = () => resolve(String(reader.result).split(",")[1]);
    reader.readAsDataURL(file);
  });
}
export function saveBlob(blob: Blob, name: string) {
  const url = URL.createObjectURL(blob),
    a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
export function FileAttachments({
  files,
  upload,
  download,
  remove,
  types = standard,
  limit = 5 * 1024 * 1024,
}: {
  files: AttachmentFile[];
  upload?: (file: File) => Promise<unknown>;
  download: (file: AttachmentFile, inline: boolean) => Promise<Blob>;
  remove?: (file: AttachmentFile) => Promise<unknown>;
  types?: Record<string, string[]>;
  limit?: number;
}) {
  const [preview, setPreview] = useState<{
      url: string;
      file: AttachmentFile;
    }>(),
    [deleting, setDeleting] = useState<AttachmentFile>();
  const activeUrl = useRef<string | undefined>(undefined);
  useEffect(
    () => () => {
      if (activeUrl.current) URL.revokeObjectURL(activeUrl.current);
    },
    [],
  );
  function closePreview() {
    if (activeUrl.current) URL.revokeObjectURL(activeUrl.current);
    activeUrl.current = undefined;
    setPreview(undefined);
  }
  const add = useMutation({
    mutationFn: async (selected: File[]) => {
      for (const file of selected) {
        if (!validFile(file, types, limit))
          throw new Error(`${t.invalid}: ${file.name}`);
      }
      for (const file of selected) await upload?.(file);
    },
  });
  const get = useMutation({
    mutationFn: async ({
      file,
      inline,
    }: {
      file: AttachmentFile;
      inline: boolean;
    }) => {
      const blob = await download(file, inline);
      if (inline) {
        closePreview();
        const url = URL.createObjectURL(blob);
        activeUrl.current = url;
        setPreview({ url, file });
      } else saveBlob(blob, file.file_name);
    },
  });
  const del = useMutation({
    mutationFn: async () => {
      await remove?.(deleting!);
    },
    onSuccess: () => setDeleting(undefined),
  });
  return (
    <section className="stack attachments">
      <h3>{t.files}</h3>
      {upload ? (
        <label
          className="attachments-drop"
          onDragOver={(e) => e.preventDefault()}
          onDrop={(e) => {
            e.preventDefault();
            if (!add.isPending) add.mutate([...e.dataTransfer.files]);
          }}
        >
          <span>{t.drop}</span>
          <input
            aria-label={t.add}
            type="file"
            className="attachments-input"
            multiple
            accept={Object.values(types).flat().join(",")}
            disabled={add.isPending}
            onChange={(e) => {
              add.mutate([...(e.target.files ?? [])]);
              e.target.value = "";
            }}
          />
          <small className="muted">
            {Math.floor(limit / 1024 / 1024)} МБ ·{" "}
            {Object.values(types).flat().join(", ")}
          </small>
        </label>
      ) : (
        <p className="muted">{t.readOnly}</p>
      )}
      {(add.isPending || get.isPending) && <p role="status">{t.loading}</p>}
      {(add.error ?? get.error ?? del.error) && (
        <p role="alert">
          {[add.error, get.error, del.error]
            .filter(Boolean)
            .map((error) =>
              error instanceof ApiError
                ? failure(error)
                : error instanceof Error
                  ? error.message
                  : failure(error),
            )
            .join(" · ")}
        </p>
      )}
      {!files.length && <p className="muted">{t.empty}</p>}
      {files.map((file) => (
        <div className="attachments-file" key={file.id}>
          <span>
            {file.file_name}{" "}
            <small className="muted">{Math.ceil(file.size / 1024)} КБ</small>
          </span>
          <div className="row">
            {["image/png", "image/jpeg", "application/pdf"].includes(
              file.mime_type,
            ) && (
              <Button
                type="button"
                disabled={get.isPending}
                onClick={() => get.mutate({ file, inline: true })}
              >
                {t.preview}
              </Button>
            )}
            <Button
              type="button"
              disabled={get.isPending}
              onClick={() => get.mutate({ file, inline: false })}
            >
              {t.download}
            </Button>
            {remove && file.can_delete && (
              <Button
                type="button"
                disabled={del.isPending}
                onClick={() => setDeleting(file)}
              >
                {t.remove}
              </Button>
            )}
          </div>
        </div>
      ))}
      <Dialog
        open={!!preview}
        onOpenChange={(v) => {
          if (!v) closePreview();
        }}
        description={t.preview}
        title={preview?.file.file_name ?? t.preview}
      >
        {preview &&
          (preview.file.mime_type === "application/pdf" ? (
            <iframe
              className="attachments-preview"
              src={preview.url}
              title={preview.file.file_name}
            />
          ) : (
            <img
              className="attachments-preview"
              src={preview.url}
              alt={preview.file.file_name}
            />
          ))}
      </Dialog>
      <Dialog
        open={!!deleting}
        onOpenChange={(v) => {
          if (!v && !del.isPending) setDeleting(undefined);
        }}
        description={t.confirm}
        title={t.confirm}
      >
        <p>{deleting?.file_name}</p>
        <Failure error={del.error} />
        <Button disabled={del.isPending} onClick={() => del.mutate()}>
          {t.remove}
        </Button>
      </Dialog>
    </section>
  );
}
export default function Attachments({
  objectType,
  objectId,
  onChanged,
}: {
  objectType: string;
  objectId: string;
  onChanged?: () => void;
}) {
  const client = useQueryClient(),
    key = ["platform", "attachments", objectType, objectId];
  const query = useQuery({
    queryKey: key,
    queryFn: ({ signal }) =>
      result(
        api.GET("/v3/files/{object_type}/{object_id}", {
          params: { path: { object_type: objectType, object_id: objectId } },
          signal,
        }),
      ),
  });
  async function refresh() {
    await client.invalidateQueries({ queryKey: key });
    onChanged?.();
  }
  return (
    <>
      <State query={query} />
      {query.data && (
        <FileAttachments
          files={query.data.attachments}
          types={query.data.types}
          limit={query.data.max_bytes}
          upload={
            query.data.can_upload
              ? async (file) => {
                  await result(
                    api.POST("/v3/files/{object_type}/{object_id}", {
                      params: {
                        path: { object_type: objectType, object_id: objectId },
                      },
                      body: {
                        object_version: (
                          client.getQueryData<typeof query.data>(key) ??
                          query.data
                        ).object_version,
                        file_name: file.name,
                        mime_type: file.type,
                        content_base64: await encodedFile(file),
                        note: "",
                      },
                    }),
                  );
                  await refresh();
                }
              : undefined
          }
          download={(file, inline) =>
            result(
              api.GET("/v3/files/{attachment_id}/download", {
                params: { path: { attachment_id: file.id }, query: { inline } },
                parseAs: "blob",
              }),
            )
          }
          remove={async (file) => {
            await result(
              api.DELETE("/v3/files/{attachment_id}", {
                params: { path: { attachment_id: file.id } },
                body: { object_version: query.data.object_version },
              }),
            );
            await refresh();
          }}
        />
      )}
    </>
  );
}
