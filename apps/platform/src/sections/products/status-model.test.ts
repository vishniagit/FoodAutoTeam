import { describe, expect, it } from "vitest";
import {
  canChangeStatus,
  isOff,
  moscowToday,
  quickDate,
  statusFilter,
  validateStatus,
  type StatusForm,
} from "./status-model";
import { s } from "./status-copy";
const form: StatusForm = {
  status: "paused",
  reason: "season",
  note: "",
  resume_on: "2026-11-17",
};
const reasons = ["season", "other", "discontinued"];
describe("SKU lifecycle form", () => {
  it("requires a known reason and a comment for other", () => {
    expect(validateStatus({ ...form, reason: "" }, reasons, "2026-11-17")).toBe(
      s.requiredReason,
    );
    expect(
      validateStatus({ ...form, reason: "unknown" }, reasons, "2026-11-17"),
    ).toBe(s.requiredReason);
    expect(
      validateStatus(
        { ...form, reason: "other", note: "  " },
        reasons,
        "2026-11-17",
      ),
    ).toBe(s.requiredNote);
    expect(
      validateStatus(
        { ...form, reason: "other", note: "Причина" },
        reasons,
        "2026-11-17",
      ),
    ).toBeNull();
    expect(validateStatus({ ...form, note: "я".repeat(501) }, reasons)).toBe(
      s.longNote,
    );
  });
  it("accepts today or an empty date and rejects past or impossible dates", () => {
    expect(validateStatus(form, reasons, "2026-11-17")).toBeNull();
    expect(
      validateStatus({ ...form, resume_on: "" }, reasons, "2026-11-17"),
    ).toBeNull();
    expect(
      validateStatus(
        { ...form, resume_on: "2026-11-16" },
        reasons,
        "2026-11-17",
      ),
    ).toBe(s.past);
    expect(
      validateStatus(
        { ...form, resume_on: "2026-02-30" },
        reasons,
        "2026-11-17",
      ),
    ).toBe(s.invalidDate);
  });
  it("uses the Moscow date and clamps calendar months", () => {
    expect(moscowToday(new Date("2026-11-16T21:01:00Z"))).toBe("2026-11-17");
    expect(quickDate(0, "2026-11-17")).toBe("2026-12-01");
    expect(quickDate(1, "2027-01-31")).toBe("2027-02-28");
    expect(quickDate(2, "2026-11-30")).toBe("2027-02-28");
  });
  it("maps the off filter and supports only the write permission", () => {
    expect(statusFilter("off")).toBe("off");
    expect(statusFilter("all")).toBe("");
    expect(statusFilter(null)).toBeUndefined();
    expect(statusFilter("injected")).toBeUndefined();
    expect(isOff("paused") && isOff("archived")).toBe(true);
    expect(isOff("draft")).toBe(false);
    expect(canChangeStatus(["catalog.read"])).toBe(false);
    expect(canChangeStatus(["catalog.write"])).toBe(true);
  });
});
