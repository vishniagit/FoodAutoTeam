import { render, screen, cleanup } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import userEvent from "@testing-library/user-event";
import { BrowserNotifications } from "./Notifications";
import { mobileCopy as t } from "../i18n/mobile";
import { notificationPath, unreadLabel } from "./notification-model";
import { assistantPage, safeMarkdownLink } from "./assistant-model";
import { Markdown } from "./Markdown";
import { fitText } from "../sections/editor/text-layout";
import { safeReturn } from "./model";
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  localStorage.clear();
});
it("maps legacy notifications to platform destinations and rejects external destinations", () => {
  expect(notificationPath("/sales/reviews")).toBe("/feedback");
  expect(notificationPath("/products/sku-1")).toBe("/products/sku-1");
  expect(notificationPath("/tasks/approvals?id=a")).toBe("/home");
  expect(notificationPath("/actions/a-1")).toContain("action=a-1");
  expect(safeReturn(notificationPath("/actions/a-1"))).toBe(
    "/factory?tab=queue&action=a-1",
  );
  expect(notificationPath("/factory?tab=queue&action=a-1")).toBe(
    "/factory?tab=queue&action=a-1",
  );
  expect(safeReturn("/factory?tab=queue&action=../../bad")).toBe("/home");
  expect(safeReturn("/autopilot?tab=queue&action=a-1")).toBe("/autopilot?tab=queue&action=a-1");
  expect(safeReturn("/autopilot?tab=queue&action=../../bad")).toBe("/home");
  for (const view of ["mine", "approvals_mine", "approvals_sent"])
    expect(safeReturn(`/tasks?view=${view}`)).toBe(`/tasks?view=${view}`);
  for (const path of [
    "https://evil.invalid",
    "//evil.invalid",
    "/\\evil.invalid",
    "javascript:alert(1)",
    "/legacy/tool",
  ])
    expect(notificationPath(path)).toBeNull();
  expect(unreadLabel(100)).toBe("99+");
  expect(unreadLabel(0)).toBe("0");
});
it("passes only a valid assistant page and escapes HTML and unsafe Markdown links", () => {
  expect(assistantPage("/products/sku-1")).toBe("/products/sku-1");
  expect(assistantPage("/products/sku?token=private")).toBe("/products");
  expect(safeMarkdownLink("javascript:alert(1)")).toBeUndefined();
  render(
    <Markdown
      text={
        "## Итог\n**Ответ** <img src=x onerror=alert(1)>\n[Плохо](javascript:evil)\n[Документ](/products)\n- Один\n- Два\n```html\n<script>evil()</script>\n```"
      }
    />,
  );
  expect(screen.getByRole("heading", { name: "Итог" })).toBeTruthy();
  expect(
    screen.getByRole("link", { name: "Документ" }).getAttribute("href"),
  ).toBe("/products");
  expect(document.querySelector("img, script")).toBeNull();
  expect(screen.getAllByRole("listitem")).toHaveLength(2);
});
it("fits long Russian headings into safe rectangles without splitting words", () => {
  const text = "Очень длинный русский заголовок с длиннымсловомвнутри";
  const measure = (value: string, size: number) => value.length * size * 0.6;
  const layout = fitText(text, 200, 80, 50, measure);
  expect(layout.text.replace(/\n/g, " ")).toBe(text);
  expect(
    layout.text.split("\n").every((line) => measure(line, layout.size) <= 200),
  ).toBe(true);
  expect(
    layout.text.split("\n").length * layout.size * 1.18,
  ).toBeLessThanOrEqual(80);
});
it("enables and disables service-worker notifications on this device without revoking browser permission", async () => {
  vi.stubGlobal("Notification", {
    permission: "granted",
    requestPermission: vi.fn().mockResolvedValue("granted"),
  });
  vi.stubGlobal("isSecureContext", true);
  vi.stubGlobal("navigator", {
    serviceWorker: {
      getRegistration: vi.fn().mockResolvedValue({ active: {} }),
    },
  });
  render(<BrowserNotifications subject="person" />);
  await userEvent.click(screen.getByRole("button", { name: t.browserOff }));
  expect(await screen.findByText(t.browserEnabled)).toBeTruthy();
  await userEvent.click(screen.getByRole("button", { name: t.browserOn }));
  expect(await screen.findByText(t.browserDisabled)).toBeTruthy();
  expect(Notification.permission).toBe("granted");
});
it("explains unsupported browsers and denied permission", () => {
  vi.stubGlobal("Notification", { permission: "denied" });
  vi.stubGlobal("isSecureContext", true);
  vi.stubGlobal("navigator", { serviceWorker: {} });
  const view = render(<BrowserNotifications subject="person" />);
  expect(screen.getByText(t.browserDenied)).toBeTruthy();
  expect(screen.queryByRole("button")).toBeNull();
  view.unmount();
  vi.stubGlobal("isSecureContext", false);
  render(<BrowserNotifications subject="person" />);
  expect(screen.getByText(t.browserUnsupported)).toBeTruthy();
});
