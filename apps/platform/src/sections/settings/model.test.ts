import { describe, expect, it } from "vitest";
import {
  availableTabs,
  clock,
  invitationUrl,
  minute,
  notificationPrefs,
  quietValid,
} from "./model";
describe("Настройки: права и формы", () => {
  it("скрывает управление пользователями, аудит и автоматизацию от менеджера", () => {
    const tabs = availableTabs({
      roles: ["marketplace_manager"],
      permissions: ["team.read", "integrations.read", "notifications.read", "system_health.read"],
    });
    expect(tabs).toContain("profile");
    expect(tabs).toContain("notifications");
    expect(tabs).not.toContain("system");
    expect(tabs).not.toContain("ai");
    expect(tabs).not.toContain("users");
    expect(tabs).not.toContain("audit");
    expect(tabs).not.toContain("automation");
  });
  it("показывает служебные вкладки администратору с нужными правами", () => {
    const permissions = ["notifications.read", "system_health.read"];
    expect(availableTabs({ roles: ["admin"], permissions })).toEqual(expect.arrayContaining(["system", "ai"]));
    expect(availableTabs({ roles: ["head"], permissions })).not.toEqual(expect.arrayContaining(["system", "ai"]));
    expect(availableTabs({ roles: ["head"], permissions }, true)).toEqual(expect.arrayContaining(["system", "ai"]));
  });
  it("не открывает пользователей по одному permission без управляющей роли", () =>
    expect(
      availableTabs({ roles: ["designer"], permissions: ["team.write"] }),
    ).not.toContain("users"));
  it("принимает тихое время через полночь и отвергает неполный интервал", () => {
    expect(quietValid("23:00", "08:00")).toBe(true);
    expect(quietValid("", "")).toBe(true);
    for (const pair of [
      ["23:00", ""],
      ["08:00", "08:00"],
      ["25:00", "08:00"],
    ])
      expect(quietValid(...(pair as [string, string]))).toBe(false);
    expect(minute("00:00")).toBe(0);
    expect(clock(0)).toBe("00:00");
    expect(clock(null)).toBe("");
  });
  it("сохраняет версию настроек и отключённое состояние", () =>
    expect(
      notificationPrefs({
        version: 3,
        enabled: false,
        timezone: "UTC",
        quiet_start: 0,
        quiet_end: 60,
        kinds: [],
      }),
    ).toEqual({
      version: 3,
      enabled: false,
      timezone: "UTC",
      quiet_start: 0,
      quiet_end: 60,
      kinds: [],
    }));
  it("разрешает только локальную ссылку приглашения с секретом во фрагменте", () => {
    expect(invitationUrl("/login#setup=secret", "http://localhost")).toBe(
      "http://localhost/login#setup=secret",
    );
    for (const path of [
      "https://evil.example/login#setup=s",
      "/login?setup=s",
      "/home#setup=s",
    ])
      expect(() => invitationUrl(path, "http://localhost")).toThrow();
  });
});
