import { afterEach, beforeEach, expect, it, vi } from "vitest";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { api } from "../../api/client";
import type { Me } from "../../shell/model";
import { QuickCreate } from "../tasks/QuickCreate";
import { TaskTypeFields } from "../tasks/TaskTypeFields";
import type { TaskDetail } from "../tasks/model";
import TaskTypes from "../settings/TaskTypes";
import Automations from "./Automations";
import { typesKey, fieldsKey, type CompanyType } from "./data";
import { automationKey, type Catalog } from "./model";
vi.mock("../../ui/SidePanel", () => ({
  SidePanel: ({
    open,
    children,
    footer,
  }: {
    open: boolean;
    children: ReactNode;
    footer: ReactNode;
  }) =>
    open ? (
      <div role="dialog">
        {children}
        {footer}
      </div>
    ) : null,
}));
vi.mock("../../ui/primitives", async (original) => ({
  ...(await original<typeof import("../../ui/primitives")>()),
  Select: ({
    label,
    value,
    options,
    onChange,
    disabled,
  }: {
    label: string;
    value: string;
    disabled?: boolean;
    options: { value: string; label: string }[];
    onChange: (value: string) => void;
  }) => (
    <label>
      {label}
      <select
        aria-label={label}
        value={value}
        disabled={disabled}
        onChange={(e) => onChange(e.target.value)}
      >
        {options.map((o) => (
          <option value={o.value} key={o.value}>
            {o.label}
          </option>
        ))}
      </select>
    </label>
  ),
}));
beforeEach(() =>
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      unobserve() {}
      disconnect() {}
    },
  ),
);
const mockApi = api as unknown as Record<
  "GET" | "POST" | "PUT" | "PATCH",
  (...args: unknown[]) => Promise<unknown>
>;
const clients: QueryClient[] = [];
afterEach(() => {
  cleanup();
  clients.forEach((c) => c.clear());
  clients.length = 0;
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});
const type: CompanyType = {
  code: "c_launch",
  name: "Акция",
  role: "marketplace_manager",
  priority: "high",
  due_days: 3,
  stages: ["Подготовка", "Итоги"],
  checklist: ["Цены"],
  active: true,
  version: 1,
  custom: true,
};
const me = {
  id: "head",
  roles: ["head"],
  available_roles: { head: "Руководитель", marketplace_manager: "Менеджер" },
  permissions: ["tasks.read", "tasks.write", "team.write", "automation.write"],
} as unknown as Me;
const response = (data: unknown, status = 200) =>
  ({
    data: status < 400 ? data : undefined,
    error: status >= 400 ? data : undefined,
    response: new Response("{}", { status }),
  }) as never;
function mount(node: ReactNode, writable = true) {
  const client = new QueryClient({
    defaultOptions: {
      queries: { retry: false, staleTime: Infinity },
      mutations: { retry: false },
    },
  });
  client.setQueryData([...typesKey, false], {
    items: [type],
    roles: [{ id: "marketplace_manager", label: "Менеджер" }],
    can_configure: writable,
  });
  client.setQueryData([...typesKey, true], {
    items: [type],
    roles: [{ id: "marketplace_manager", label: "Менеджер" }],
    can_configure: writable,
  });
  clients.push(client);
  render(<QueryClientProvider client={client}>{node}</QueryClientProvider>);
  return client;
}
it("быстрая задача получает defaults типа и сохраняет пользовательские правки", async () => {
  const post = vi
    .spyOn(mockApi, "POST")
    .mockImplementation(async () =>
      response({ id: "created", title: "Акция" }),
    );
  mount(<QuickCreate me={me} people={[]} />);
  fireEvent.change(screen.getByLabelText("Тип"), {
    target: { value: "c_launch" },
  });
  expect((screen.getByLabelText("Роль") as HTMLSelectElement).value).toBe(
    type.role,
  );
  expect((screen.getByLabelText("Приоритет") as HTMLSelectElement).value).toBe(
    "high",
  );
  expect((screen.getByLabelText("Срок") as HTMLInputElement).value).toMatch(
    /^\d{4}-\d{2}-\d{2}$/,
  );
  fireEvent.change(screen.getByLabelText("Приоритет"), {
    target: { value: "normal" },
  });
  fireEvent.change(screen.getByLabelText("Срок"), {
    target: { value: "2026-12-05" },
  });
  fireEvent.change(screen.getByLabelText("Новая задача…"), {
    target: { value: "Акция недели" },
  });
  fireEvent.submit(
    screen.getByRole("button", { name: "Добавить" }).closest("form")!,
  );
  await waitFor(() =>
    expect(post).toHaveBeenCalledWith(
      "/v3/tasks",
      expect.objectContaining({
        body: expect.objectContaining({
          type_code: "c_launch",
          role: type.role,
          priority: "normal",
          due_on: "2026-12-05",
        }),
      }),
    ),
  );
});
it("создаёт тип с этапами и чек-листом в заданном порядке", async () => {
  vi.spyOn(mockApi, "GET").mockImplementation(async () =>
    response({ items: [] }),
  );
  const post = vi
    .spyOn(mockApi, "POST")
    .mockImplementation(async () => response(type, 201));
  mount(<TaskTypes me={me} />);
  fireEvent.click(screen.getByRole("button", { name: "Создать тип" }));
  fireEvent.change(screen.getByLabelText("Название"), {
    target: { value: "Новый запуск" },
  });
  for (const [label, values] of [
    ["Этапы", ["Подготовка", "Запуск"]],
    ["Шаблон чек-листа", ["Согласовать"]],
  ] as const) {
    for (const [index, value] of values.entries()) {
      fireEvent.click(
        screen.getByRole("button", { name: `Добавить: ${label}` }),
      );
      fireEvent.change(screen.getByLabelText(`${label}: ${index + 1}`), {
        target: { value },
      });
    }
  }
  fireEvent.click(screen.getByRole("button", { name: "Сохранить" }));
  await waitFor(() =>
    expect(post).toHaveBeenCalledWith("/v3/task-types/company", {
      body: expect.objectContaining({
        name: "Новый запуск",
        stages: ["Подготовка", "Запуск"],
        checklist: ["Согласовать"],
      }),
    }),
  );
});
it("этап отправляется с версией; 422 видна текстом без ложного изменения", async () => {
  const task = {
    id: "t",
    version: 4,
    type_code: "c_launch",
    stage: "Подготовка",
    can_update: true,
    status: "open",
  } as TaskDetail;
  vi.spyOn(mockApi, "GET").mockImplementation(async (path) =>
    response(
      path === "/v3/custom-fields/values"
        ? { items: { t: {} } }
        : { items: [] },
    ),
  );
  const put = vi
    .spyOn(mockApi, "PUT")
    .mockImplementation(async () =>
      response({ detail: "Такого этапа нет у типа задачи" }, 422),
    );
  const client = mount(<TaskTypeFields task={task} />);
  client.setQueryData([...fieldsKey, "task"], {
    items: [],
    can_configure: true,
  });
  fireEvent.change(screen.getByLabelText("Этап"), {
    target: { value: "Итоги" },
  });
  await waitFor(() =>
    expect(put).toHaveBeenCalledWith("/v3/tasks/{identity}/stage", {
      params: { path: { identity: "t" } },
      body: { version: 4, stage: "Итоги" },
    }),
  );
  expect(
    await screen.findByText("Такого этапа нет у типа задачи"),
  ).toBeTruthy();
  expect((screen.getByLabelText("Этап") as HTMLSelectElement).value).toBe(
    "Подготовка",
  );
});
it("без права скрывает создание типов и не запрашивает автоматизации", async () => {
  const get = vi
    .spyOn(mockApi, "GET")
    .mockImplementation(async () => response({ items: [] }));
  const viewer = { ...me, permissions: ["tasks.read"] };
  mount(
    <>
      <TaskTypes me={viewer} />
      <Automations me={viewer} />
    </>,
    false,
  );
  expect(screen.queryByRole("button", { name: "Создать тип" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Создать правило" })).toBeNull();
  await waitFor(() => expect(get).toHaveBeenCalled());
  expect(get.mock.calls.some(([path]) => path === "/v3/automations")).toBe(
    false,
  );
});
it("конструктор валидирует, запускает trial, очищает результат после правки и переключает правило", async () => {
  const rule = {
    id: "r",
    version: 3,
    name: "Срочное",
    trigger: "task.created",
    conditions: [],
    actions: [{ type: "notify", roles: ["head"], text: "{title}" }],
    active: true,
    run_count: 0,
    last_run_at: null,
    last_error: null,
  };
  const catalog = {
    items: [rule],
    triggers: [
      {
        id: "task.created",
        label: "Создана задача",
        fields: [{ id: "title", label: "Название", type: "text" }],
      },
    ],
    roles: [{ id: "head", label: "Руководитель" }],
    operators: [{ id: "eq", label: "Равно" }],
    actions: [{ id: "notify", label: "Уведомить" }],
    statuses: [],
  } as Catalog;
  const get = vi
    .spyOn(mockApi, "GET")
    .mockImplementation(async (path) =>
      response(path === "/v3/automations" ? catalog : { items: [] }),
    );
  const post = vi
    .spyOn(mockApi, "POST")
    .mockImplementation(async () =>
      response({ checked: 8, matched: 2, examples: [] }),
    );
  const patch = vi
    .spyOn(mockApi, "PATCH")
    .mockImplementation(async () =>
      response({ ...rule, active: false, version: 4 }),
    );
  mount(<Automations me={me} />).setQueryData(automationKey, catalog);
  fireEvent.click(
    await screen.findByRole("button", { name: "Открыть: Срочное" }),
  );
  fireEvent.click(
    screen.getByRole("button", { name: "Проверить на прошлых событиях" }),
  );
  expect(await screen.findByText("Сработало бы 2 раз из 8")).toBeTruthy();
  expect(post).toHaveBeenCalledWith(
    "/v3/automations/trial",
    expect.objectContaining({
      body: expect.objectContaining({ name: "Срочное" }),
    }),
  );
  fireEvent.change(screen.getByLabelText("Название", { selector: "input" }), {
    target: { value: "" },
  });
  expect(screen.queryByText("Сработало бы 2 раз из 8")).toBeNull();
  fireEvent.click(
    screen.getByRole("button", { name: "Проверить на прошлых событиях" }),
  );
  expect(screen.getByRole("alert").textContent).toContain("Укажите название");
  expect(post).toHaveBeenCalledTimes(1);
  fireEvent.click(screen.getAllByRole("switch")[0]);
  await waitFor(() =>
    expect(patch).toHaveBeenCalledWith("/v3/automations/{identity}", {
      params: { path: { identity: "r" } },
      body: { version: 3, active: false },
    }),
  );
  get.mockClear();
});
