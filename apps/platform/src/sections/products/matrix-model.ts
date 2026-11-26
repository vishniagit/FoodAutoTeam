import { api } from "../../api/client";
import { NetworkError, RequestTimeoutError } from "../../api/result";
import type { components } from "../../api/schema";
import { c } from "./catalog-copy";
import { CatalogError } from "./catalog-model";
import { matrix } from "./matrix-copy";

export type MatrixSKU = components["schemas"]["MatrixSKU"];
export type MatrixIssue = components["schemas"]["MatrixIssue"];
export type MatrixPreview = components["schemas"]["MatrixPreview"];
export type MatrixResult = components["schemas"]["MatrixResult"];
export type MatrixCard = components["schemas"]["MatrixCard"];
export type Provider = MatrixCard["provider"];

export const matrixGroups = Object.keys(matrix.groups) as MatrixIssue["kind"][];

export function initialSelection(items: MatrixIssue[]) {
  return items
    .filter((item) => item.can_apply && item.default_selected)
    .map((item) => item.id);
}

export async function matrixResult<T>(
  request: Promise<{ data?: T; error?: unknown; response: Response }>,
): Promise<T> {
  const { data, error, response } = await request.catch((error: unknown) => {
    if (error instanceof NetworkError) throw new Error(matrix.network);
    if (error instanceof RequestTimeoutError) throw new Error(matrix.timeout);
    throw error;
  });
  if (response.ok && (data !== undefined || response.status === 204))
    return data as T;
  const detail =
    error && typeof error === "object" && "detail" in error
      ? error.detail
      : undefined;
  const message =
    typeof detail === "string"
      ? detail
      : response.status === 422
        ? c.validation
        : c.failed;
  throw new CatalogError(response.status, message);
}

export async function downloadMatrix() {
  const data = await matrixResult(
    api.GET("/v3/products/matrix/export", { parseAs: "blob" }),
  );
  const link = document.createElement("a");
  const url = URL.createObjectURL(data);
  link.href = url;
  link.download = "slimteam-matrix.xlsx";
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
