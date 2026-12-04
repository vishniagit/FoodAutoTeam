import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { Me } from "../../shell/model";
import Team from "./Team";
import { t } from "./copy";

vi.mock("../../experience/Navigation", async (importOriginal) => ({
  ...await importOriginal<typeof import("../../experience/Navigation")>(),
  useScreenState: () => ["chats", vi.fn()],
}));

vi.mock("./Chats", () => ({
  default: () => <p>Лента чатов</p>,
}));

afterEach(cleanup);

const me: Me = {
  id: "head",
  tenant_id: "training",
  name: "Тест",
  roles: ["head"],
  effective_roles: ["head"],
  permissions: ["team.read", "tasks.read"],
  can_read_chats: false,
  live_writes: false,
  sections: ["team"],
  domain_roles: {},
  available_roles: {},
  display_settings: {},
  prefs: {} as Me["prefs"],
};

it("shows an access message for a direct chat link without mounting a data view", () => {
  render(<Team me={me} select={vi.fn()} go={vi.fn()} />);
  expect(screen.getByText(t.chatsUnavailable)).toBeTruthy();
  expect(screen.queryByRole("tab", { name: t.tabs.chats })).toBeNull();
  expect(screen.queryByText("Лента чатов")).toBeNull();
});

it("opens chats when the server grants chat access", () => {
  render(<Team me={{ ...me, can_read_chats: true }} select={vi.fn()} go={vi.fn()} />);
  expect(screen.getByRole("tab", { name: t.tabs.chats })).toBeTruthy();
  expect(screen.getByText("Лента чатов")).toBeTruthy();
});
