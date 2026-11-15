import type { components } from "../../api/schema";
import { c } from "./catalog-copy";
export type CatalogData = components["schemas"]["CatalogData"];
export type Choice = components["schemas"]["Choice"];
export type CatalogOffer = components["schemas"]["CatalogOffer"];
export type Document =
  components["schemas"]["apps__api__domains__platform_v3__catalog_schemas__Document"];
export type Spec = components["schemas"]["SpecInput-Input"];
export class CatalogError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}
export async function catalogResult<T>(
  promise: Promise<{ data?: T; response: Response }>,
): Promise<T> {
  const { data, response } = await promise;
  if (!response.ok || data === undefined) {
    const error = (await response
      .clone()
      .json()
      .catch(() => ({}))) as { detail?: unknown };
    throw new CatalogError(
      response.status,
      response.status === 409
        ? c.conflict
        : typeof error.detail === "string"
          ? error.detail
          : response.status === 422
            ? c.validation
            : c.failed,
    );
  }
  return data;
}
export function download(file: components["schemas"]["Export"]) {
  const url = URL.createObjectURL(
    new Blob(
      [Uint8Array.from(atob(file.content_base64), (c) => c.charCodeAt(0))],
      { type: file.media_type },
    ),
  );
  const link = document.createElement("a");
  link.href = url;
  link.download = file.filename;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
export function readFile(file: File, max = 5 * 1024 * 1024): Promise<string> {
  if (file.size > max) return Promise.reject(new Error(c.fileTooLarge));
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () => reject(new Error(c.failed));
    reader.onload = () => resolve(String(reader.result).split(",")[1]);
    reader.readAsDataURL(file);
  });
}
export function initialMode(
  row: components["schemas"]["ImportRow"],
): "skip" | "create" | "existing" {
  if (row.defects.length) return "skip";
  const exact = row.candidates.filter((candidate) =>
    candidate.reasons.some((reason) =>
      ["exact_ean", "exact_internal_code"].includes(reason),
    ),
  );
  if (exact.length > 1) return "skip";
  if (exact.length === 1) return "existing";
  return row.new_product_errors.length ? "skip" : "create";
}
export function nullableNumber(value: string) {
  return value.trim() ? Number(value.replace(",", ".")) : null;
}
