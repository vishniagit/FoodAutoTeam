import { photoCopy as t } from "./photo-copy";
export const PHOTOCRAFT_CHANNEL = "foodautoteam.photocraft.v1";
export const MAX_UPLOAD = 8 * 1024 * 1024;
export const MAX_INPUT = 32 * 1024 * 1024;
const mimes = ["image/png", "image/jpeg", "image/webp"];
export type EditorMessage = { channel: string } & (
  | { type: "ready" }
  | { type: "delivered"; documentId: string }
  | { type: "export-error"; documentId: string; message?: string }
  | { type: "export"; documentId: string; bytes: ArrayBuffer; mime: string }
);
export function isEditorMessage(
  event: MessageEvent,
  frame: Window | null,
  origin: string,
  documentId: string,
): event is MessageEvent<EditorMessage> {
  const value = event.data;
  if (
    !frame ||
    event.source !== frame ||
    event.origin !== origin ||
    value?.channel !== PHOTOCRAFT_CHANNEL
  )
    return false;
  if (value.type === "ready") return true;
  if (!documentId || value.documentId !== documentId) return false;
  if (value.type === "delivered" || value.type === "export-error") return true;
  return (
    value.type === "export" &&
    value.bytes instanceof ArrayBuffer &&
    value.bytes.byteLength > 0 &&
    value.bytes.byteLength <= MAX_INPUT &&
    mimes.includes(value.mime)
  );
}
export async function normalizePhoto(
  blob: Blob,
): Promise<{ png: string; bytes: ArrayBuffer; width: number; height: number }> {
  if (!mimes.includes(blob.type) || blob.size === 0 || blob.size > MAX_INPUT)
    throw Error(t.uploadError);
  const bitmap = await createImageBitmap(blob);
  try {
    if (bitmap.width < 32 || bitmap.height < 32) throw Error(t.small);
    const scale = Math.min(1, 2000 / bitmap.width, 2000 / bitmap.height);
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(bitmap.width * scale);
    canvas.height = Math.round(bitmap.height * scale);
    if (canvas.width < 32 || canvas.height < 32) throw Error(t.narrow);
    const context = canvas.getContext("2d");
    if (!context) throw Error(t.canvas);
    context.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
    const output = await new Promise<Blob>((resolve, reject) =>
      canvas.toBlob(
        (value) => (value ? resolve(value) : reject(Error(t.png))),
        "image/png",
      ),
    );
    if (output.size > MAX_UPLOAD) throw Error(t.large);
    const bytes = await output.arrayBuffer();
    return {
      png: canvas.toDataURL("image/png"),
      bytes,
      width: canvas.width,
      height: canvas.height,
    };
  } finally {
    bitmap.close();
  }
}
export function photoHref(sku = "", asset = "") {
  const params = new URLSearchParams({ mode: "photo" });
  if (sku) params.set("sku", sku);
  if (asset) params.set("asset", asset);
  return `/editor?${params}`;
}
