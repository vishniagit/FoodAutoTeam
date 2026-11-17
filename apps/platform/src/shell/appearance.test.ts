import { beforeEach, expect, it, vi } from "vitest";
import { api } from "../api/client";
import { getMe } from "./model";
beforeEach(() => {
  localStorage.clear();
  vi.restoreAllMocks();
});
it("migrates an old server green profile and ignores its A direction", async () => {
  vi.spyOn(api as unknown as {GET:(path:string,options?:unknown)=>Promise<unknown>}, "GET").mockResolvedValue({
    data: { id: "v6-owner", prefs: { accent: "green", direction: "a" } },
    response: new Response(),
  } as never);
  expect((await getMe()).prefs).toMatchObject({
    accent: "graphite",
    direction: "b",
  });
});
it("honors an explicit green choice synced from another device after migration", async () => {
  localStorage.setItem("slimteam:v6:accent:v6-owner", "migrated");
  vi.spyOn(api as unknown as {GET:(path:string,options?:unknown)=>Promise<unknown>}, "GET").mockResolvedValue({
    data: {
      id: "v6-owner",
      prefs: { accent: "green", direction: "a", appearance_v6: true },
    },
    response: new Response(),
  } as never);
  expect((await getMe()).prefs).toMatchObject({
    accent: "green",
    direction: "b",
  });
});
