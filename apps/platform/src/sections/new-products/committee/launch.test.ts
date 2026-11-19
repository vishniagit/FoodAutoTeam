import { describe, expect, it } from "vitest";
import { notificationPath } from "../../../shell/notification-model";
import { reviewDue } from "./Launch";

describe("committee launch review", () => {
  it("unlocks a review after the cumulative calendar window ends", () => {
    expect(reviewDue(null, 30, "2026-11-19")).toBe(false);
    expect(reviewDue("2026-10-20", 30, "2026-11-18")).toBe(false);
    expect(reviewDue("2026-10-20", 30, "2026-11-19")).toBe(true);
    expect(reviewDue("2026-10-20", 60, "2026-11-19")).toBe(false);
  });

  it("keeps the review and its plan in the bell link", () => {
    const url = "/new-products?tab=committee&launch=plan-1&milestone=review_60";
    expect(notificationPath(url)).toBe(url);
  });
});
