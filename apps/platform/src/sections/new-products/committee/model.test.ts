import { describe, expect, it } from "vitest";
import { ak12 } from "../../../i18n/ak12";
import { notificationPath } from "../../../shell/notification-model";
import {
  committeePath,
  inputInstant,
  localDate,
  meetingDate,
  validPolicy,
  type Policy,
} from "./model";

const pilot: Policy = {
  members: [
    { employee_id: "head", voting: true, chair: true },
    { employee_id: "finance", voting: true, chair: false },
    { employee_id: "analyst", voting: false, chair: false },
  ],
  quorum: 2,
  require_head: true,
  require_finance: true,
  introduce_at: 75,
  rework_at: 55,
  weights: {
    demand: 25,
    margin: 25,
    fit: 15,
    supply: 15,
    risks: 10,
    packaging: 10,
  },
  weekday: 1,
  local_time: "11:00:00",
};

describe("committee routes and policy", () => {
  it("retains the private meeting link from the inbox and escapes parameters", () => {
    const route = committeePath({ meeting: "m&tab=funnel" });
    expect(route).toEqual(
      "/new-products?tab=committee&meeting=m%26tab%3Dfunnel",
    );
    expect(notificationPath(route)).toEqual(route);
    expect(notificationPath("https://example.com" + route)).toBeNull();
  });

  it("counts voting seats and checks the scale", () => {
    expect(validPolicy(pilot)).toBe(true);
    expect(validPolicy({ ...pilot, quorum: 3 })).toBe(false);
    expect(validPolicy({ ...pilot, introduce_at: 55 })).toBe(false);
    expect(
      validPolicy({ ...pilot, weights: { ...pilot.weights, demand: 24 } }),
    ).toBe(false);
    expect(ak12.quorumHint(3, 4, true, true)).toEqual(
      "Решение принимается, если голосуют минимум 3 из 4, среди них руководитель и финансы.",
    );
  });

  it("shows the meeting time in the policy timezone regardless of browser timezone", () => {
    const instant = inputInstant("2026-11-24T11:00", "Europe/Moscow");
    expect(localDate(instant, "Europe/Moscow")).toEqual("2026-11-24T11:00");
    expect(localDate(instant, "UTC")).toEqual("2026-11-24T08:00");
    expect(meetingDate(instant, "Europe/Moscow")).toContain("24.11.2026");
    expect(meetingDate(instant, "Europe/Moscow")).toContain("11:00");
  });
});
