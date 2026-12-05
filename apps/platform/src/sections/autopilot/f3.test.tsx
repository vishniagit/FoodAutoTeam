import { afterEach, expect, it, vi } from "vitest";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { api } from "../../api/client";
const mockApi = api as unknown as Record<"GET" | "PUT" | "POST", (...args: unknown[]) => Promise<unknown>>;
import DecisionPreview from "./DecisionPreview";
import { confirmLabel, decisionAmounts, decisionDiff, decisionName } from "./decision-preview";
import { f3 } from "./f3-copy";
import { p24 } from "../../i18n/p24";
import { TaskBulkActions } from "../tasks/interactions";
import { TaskStatusConfirm } from "../tasks/TaskRow";
import { moscowDate, type Task } from "../tasks/model";
import TaskRules from "./TaskRules";
import { tt } from "../tasks/tools-copy";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

it("shows readable field changes and the product without technical identifiers", () => {
  const preview = {
    product: { name: "Чай с мятой", photo_url: "/photo.png" },
    before: { card: { title: "Чай", nmID: 100 }, price: "100" },
    after: { card: { title: "Чай с мятой", nmID: 200 }, price: "110" },
  };
  const rows = decisionDiff(preview.before, preview.after);
  expect(rows.map((row) => row.label)).toEqual(["Название", "Цена"]);
  render(
    <DecisionPreview
      preview={preview}
      subject="c207c58f-1111-2222-3333-111111111111"
    />,
  );
  expect(screen.getByRole("img", { name: "Чай с мятой" })).toBeTruthy();
  expect(screen.getByText("110 ₽")).toBeTruthy();
  expect(document.body.textContent).not.toContain("nmID");
  expect(document.body.textContent).not.toContain("c207c58f");
  expect(decisionName({}, "c207c58f-1111-2222-3333-111111111111")).toBe(
    f3.productMissing,
  );
});

it("uses the Moscow date across UTC midnight", () => {
  expect(moscowDate("2026-11-15T21:30:00Z")).toBe("2026-11-16");
  expect(moscowDate("2026-11-16T00:30:00+03:00")).toBe("2026-11-16");
});

it("combines the safe decision diff with category dictionary labels", () => {
  const rows = decisionDiff(
    { card: { attributes: [{ id: "color", value: "1" }, { id: "size", value: "S" }] }, price: "100" },
    { card: { attributes: [{ id: "color", value: "2" }, { id: "size", value: "M" }] }, price: "110" },
    "",
    [{ id: "color", name: "Цвет", values: [{ id: "1", value: "Белый" }, { id: "2", value: "Зелёный" }] }],
  );
  expect(rows).toEqual([
    { label: "Цвет", before: "Белый", after: "Зелёный" },
    { label: "Характеристика", before: "S", after: "M" },
    { label: "Цена", before: "100 ₽", after: "110 ₽" },
  ]);
});

it("waits for explicit confirmation before a final task transition", async () => {
  const save = vi.fn().mockResolvedValue(undefined);
  render(<TaskStatusConfirm value="done" close={() => {}} save={save} />);
  expect(save).not.toHaveBeenCalled();
  expect(screen.getByText(f3.undoHint)).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: p24.confirm }));
  await waitFor(() => expect(save).toHaveBeenCalledOnce());
});

it("sends 200 selected tasks as one server batch with one undo receipt", async () => {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  const post = vi
    .spyOn(mockApi, "POST")
    .mockResolvedValue({
      data: {
        items: [],
        undo_id: "receipt",
        undo_until: new Date(Date.now() + 10_000).toISOString(),
      },
      response: new Response("{}"),
    } as never);
  const selected = Array.from(
    { length: 200 },
    (_, i) =>
      ({
        id: String(i),
        version: 1,
        status: "open",
        can_update: true,
        allowed_transitions: ["cancelled"],
      }) as Task,
  );
  render(
    <QueryClientProvider client={client}>
      <TaskBulkActions selected={selected} clear={() => {}} />
    </QueryClientProvider>,
  );
  fireEvent.click(screen.getByRole("button", { name: p24.status }));
  expect(post).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: p24.confirm }));
  await waitFor(() => expect(post).toHaveBeenCalledOnce());
  expect(post.mock.calls[0]?.[0]).toBe("/v3/interaction/task-batches");
  expect(
    (post.mock.calls[0]?.[1] as { body: { items: unknown[] } }).body.items,
  ).toHaveLength(200);
  client.clear();
});

it("shows counters and warns before saving a rule without a matching trial", async () => {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  const data = {
    items: [
      {
        code: "S6",
        name: "Низкая оценка",
        role: "marketplace_manager",
        role_name: "Менеджер",
        mode: "active",
        version: 1,
        config: { rating: 3 },
        assignee_id: null,
        days: 1,
        created: 4,
        open: 3,
        overdue: 2,
        unassigned: 1,
        mass: 0,
        high: 0,
        closed: 0,
        held: 0,
        hints: ["stuck"],
        last_run_at: null,
      },
    ],
    people: [],
    can_configure: true,
  };
  vi.spyOn(mockApi, "GET").mockImplementation(async () => ({
    data,
    response: new Response("{}"),
  }) as never);
  const put = vi
    .spyOn(mockApi, "PUT")
    .mockResolvedValue({ data, response: new Response("{}") } as never);
  render(
    <QueryClientProvider client={client}>
      <TaskRules />
    </QueryClientProvider>,
  );
  expect(await screen.findByText(f3.hints.stuck)).toBeTruthy();
  expect(screen.getByRole("columnheader", { name: (name) => name.startsWith(f3.workdays) })).toBeTruthy();
  expect(screen.getByRole("button", { name: f3.run })).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: tt.edit }));
  expect(screen.getByText(f3.trialWarning)).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: tt.save }));
  expect(put).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: f3.saveAnyway }));
  await waitFor(() => expect(put).toHaveBeenCalledOnce());
  client.clear();
});

it("compares saved prices and bids and leaves their unknown baselines blank", () => {
  expect(decisionAmounts("price", { before: { price: "100" }, after: { price: 105 } })).toEqual({
    before: "100 ₽", after: "105 ₽", change: "+5,00 %",
  });
  expect(decisionAmounts("ads_cluster_bid", { before: { bid: "0" }, after: { bid: "50" } })).toEqual({
    before: "0 ₽", after: "50 ₽", change: null,
  });
  expect(decisionAmounts("price", { before: { price: "" } })).toEqual({
    before: null, after: null, change: null,
  });
  expect(decisionAmounts("review_reply", {})).toBeUndefined();
  expect(confirmLabel([{ kind: "price" }, { kind: "price" }])).toBe("Подтвердить изменения цены (2)");
  expect(confirmLabel([{ kind: "price" }, { kind: "ads_cluster_bid" }])).toBe("Подтвердить решения (2)");
});
