import { expect, it } from "vitest";
import { pendingIdeas, proposedTransition, transitionTargets } from "./model";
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

it("показывает в очереди решений только идеи на рассмотрении", () => {
  expect(pendingIdeas([{ key: "approval", count: 12 }, { key: "committee", count: 3 }])).toBe(3);
  expect(pendingIdeas([{ key: "approval", count: 12 }])).toBe(0);
});

it("предлагает доступные направления для роли и этапа", () => {
  const idea = { id: "idea", title: "Перекус", stage: "committee", kind: "idea", version: 1, updated_at: "" } as const;
  expect(transitionTargets(idea, true, false)).toEqual([]);
  expect(transitionTargets(idea, true, true)).toEqual(["approved", "rejected"]);
  expect(transitionTargets({ ...idea, committee_managed: true }, true, true)).toEqual([]);
  expect(transitionTargets({ ...idea, stage: "draft" }, true, false)).toEqual(["committee"]);
});
