import { request } from "@playwright/test";
import { spawnSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
const directory = dirname(fileURLToPath(import.meta.url));
const root = resolve(directory, "../../..");
const work = process.env.TMPDIR || "/tmp/codex-P31-work";
if (!work.startsWith("/tmp/codex-P31-"))
  throw Error("P31 temporary directory required");
const fixture = JSON.parse(readFileSync(resolve(work, "fixture.json"), "utf8"));
const base = "http://127.0.0.1:13168";
const env = {
  ...process.env,
  BASE: base,
  ROLES: process.env.P31_SWEEP_ROLES || "head,manager,designer",
  ROUTES: "/tasks",
  MAX_TABS: "20",
  OUT: process.env.P31_SWEEP_OUT || resolve(work, "sweep"),
  NODE_OPTIONS: [
    process.env.NODE_OPTIONS,
    "--import=" + resolve(directory, "p31-sweep-hooks.mjs"),
  ]
    .filter(Boolean)
    .join(" "),
};
for (const role of ["head", "manager", "designer"]) {
  const api = await request.newContext();
  const account = fixture.accounts[role];
  const login = await api.post(base + "/api/auth/local/login", {
    headers: { Origin: base },
    data: account,
  });
  if (!login.ok()) throw Error("Fixture login: " + role);
  const me = await (await api.get(base + "/api/v3/me")).json();
  const changed = await api.put(base + "/api/v3/me/prefs", {
    headers: { Origin: base },
    data: {
      ...me.prefs,
      help_progress: {
        "shell-v1": "done",
        "tasks-v1": "done",
        "home-v1": "done",
      },
      tasks: {
        view: "list",
        scope: "team",
        status: "active",
        assignee_id: "",
        source: "",
        overdue: false,
      },
      open_tabs: [],
      density: "comfort",
    },
  });
  if (!changed.ok()) throw Error("Fixture preferences: " + role);
  env[role.toUpperCase() + "_LOGIN"] = account.login;
  env[role.toUpperCase() + "_PASSWORD"] = account.password;
  await api.dispose();
}
const result = spawnSync("bash", ["tools/ui-check/sweep.sh"], {
  cwd: root,
  env,
  stdio: "inherit",
});
process.exitCode = result.status ?? 1;
