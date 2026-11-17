import { expect, it } from "vitest";
import { imageResult } from "./images-api";
import { imagesCopy as t } from "./images-copy";

it("preserves actionable runner and budget errors from the typed client", async () => {
  await expect(
    imageResult(
      Promise.resolve({
        response: new Response(null, { status: 409 }),
        error: { detail: "Месячный бюджет ИИ исчерпан" },
      }),
    ),
  ).rejects.toThrow("Месячный бюджет ИИ исчерпан");
  await expect(
    imageResult(
      Promise.resolve({
        response: new Response(null, { status: 503 }),
        error: { detail: "Раннер изображений выключен" },
      }),
    ),
  ).rejects.toThrow("Раннер изображений выключен");
});
it("uses a readable fallback for validation arrays and unexpected server errors", async () => {
  await expect(
    imageResult(
      Promise.resolve({
        response: new Response(null, { status: 422 }),
        error: { detail: [{ msg: "Invalid field" }] },
      }),
    ),
  ).rejects.toThrow(t.error);
  await expect(
    imageResult(
      Promise.resolve({ response: new Response(null, { status: 504 }) }),
    ),
  ).rejects.toThrow(t.error);
});
