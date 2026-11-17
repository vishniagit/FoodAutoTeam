import { imagesCopy as t } from "./images-copy";

export async function imageResult<T>(
  request: Promise<{ data?: T; error?: unknown; response: Response }>,
): Promise<T> {
  const { data, error, response } = await request;
  if (response.ok && data !== undefined) return data;
  const detail =
    error && typeof error === "object" && "detail" in error
      ? error.detail
      : null;
  throw Error(
    typeof detail === "string" && detail.length <= 500 && response.status < 504
      ? detail
      : t.error,
  );
}
