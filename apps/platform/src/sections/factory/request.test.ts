import { expect, it } from "vitest";
import { ApiError } from "../../shell/model";
import { result } from "./request";
it("shows the backend's disabled-AI reason and retains the HTTP status", async () => {
  const request = result(
    Promise.resolve({
      error: { detail: "ИИ-функция выключена" },
      response: new Response(null, { status: 409 }),
    }),
  );
  await expect(request).rejects.toBeInstanceOf(ApiError);
  await expect(request).rejects.toMatchObject({
    status: 409,
    message: "ИИ-функция выключена",
  });
});
it("returns typed successful data and provides a Russian fallback for an unavailable server", async () => {
  await expect(
    result(
      Promise.resolve({ data: { valid: true }, response: new Response() }),
    ),
  ).resolves.toEqual({ valid: true });
  await expect(
    result(Promise.resolve({ response: new Response(null, { status: 503 }) })),
  ).rejects.toMatchObject({ message: "Не удалось выполнить запрос" });
});
