import { expect, it } from "vitest";
import {
  initialSelection,
  matrixResult,
  type MatrixIssue,
} from "./matrix-model";

it("selects only explicitly recommended applicable issues", () => {
  const issue = (
    id: string,
    can_apply: boolean,
    default_selected: boolean,
  ): MatrixIssue => ({
    id,
    can_apply,
    default_selected,
    kind: "card_link",
    row: 2,
    code: "MX",
    sku_id: null,
    offer_id: null,
    provider: null,
    message: "Карточка",
    href: null,
    decision_actions: [],
  });
  expect(
    initialSelection([
      issue("safe", true, true),
      issue("manual", true, false),
      { ...issue("status", true, false), kind: "status_differs" },
      issue("invalid", false, true),
    ]),
  ).toEqual(["safe"]);
});

it("keeps the reservation reason and accepts a bodyless release", async () => {
  const error = {
    response: new Response(null, { status: 409 }),
    error: { detail: "Код зарезервирован" },
  };
  await expect(matrixResult(Promise.resolve(error))).rejects.toThrow(
    "Код зарезервирован",
  );
  await expect(
    matrixResult(
      Promise.resolve({ response: new Response(null, { status: 204 }) }),
    ),
  ).resolves.toBeUndefined();
});
