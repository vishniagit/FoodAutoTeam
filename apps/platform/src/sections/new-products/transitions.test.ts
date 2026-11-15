import { expect, it } from "vitest";
import { proposedTransition } from "./model";
it("permits reconsideration and next-stage proposals only when offered by the core", () => {
  expect(
    proposedTransition(
      "dossier",
      "brief",
      ["reconsider"],
      "production",
      "Нужен образец",
    ),
  ).toBe("reconsider");
  expect(
    proposedTransition(
      "dossier",
      "production",
      ["advance"],
      "production",
      "Нужен образец",
    ),
  ).toBeNull();
  expect(
    proposedTransition("dossier", "production", ["advance"], "production"),
  ).toBe("advance");
  expect(proposedTransition("idea", "approved", ["submit"])).toBeNull();
  expect(proposedTransition("idea", "committee", ["submit"])).toBe("submit");
  expect(proposedTransition("idea", "approved", [])).toBeNull();
});
