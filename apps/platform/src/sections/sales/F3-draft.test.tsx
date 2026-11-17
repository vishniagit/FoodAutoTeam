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
// Keep Vitest mock inference bounded for the generated generic API client.
const mockApi = api as unknown as Record<"GET" | "POST" | "PUT" | "PATCH" | "DELETE", (...args: unknown[]) => Promise<unknown>>;
import type { components } from "../../api/schema";
import { Draft } from "./Prices";
import { sales } from "./copy";
import { decisionResult, DecisionError } from "../autopilot/decision-result";
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

it("keeps the price corridor refusal and step warning visible after creating a draft", async () => {
  const client = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    }),
    done = vi.fn();
  const post = vi.spyOn(mockApi, "POST").mockResolvedValue({
    data: {
      items: [
        {
          id: "draft",
          preview: {
            before: { price: "100" },
            after: { price: "200" },
            validation_errors: ["Цена вне коридора товара"],
            validation_warnings: ["Большой шаг цены"],
            product: { name: "Чай" },
          },
        },
      ],
      batch_id: null,
    },
    response: new Response("{}", { status: 201 }),
  } as never);
  const row: components["schemas"]["PriceItem"] = {
    id: "sku",
    code: "tea",
    name: "Чай",
    provider: "ozon",
    offer_id: "one",
    price: { value: "100", known_value: "100", complete: true },
    buyer_price: { value: "100", known_value: "100", complete: true },
    index: { value: null, complete: false, reason: "нет данных" },
    discount: { value: "0", known_value: "0", complete: true },
    promotion: null,
    action_context: { offer_id: "one", before: { price: "100" } },
  };
  render(
    <QueryClientProvider client={client}>
      <Draft edit={{ row, kind: "price" }} close={() => {}} done={done} />
    </QueryClientProvider>,
  );
  const price = screen.getByLabelText(sales.newPrice);
  fireEvent.change(price, { target: { value: "200" } });
  fireEvent.click(screen.getByRole("button", { name: sales.draft }));
  await screen.findByText("Большой шаг цены");
  expect(screen.getByRole("alert").textContent).toContain(
    "Цена вне коридора товара",
  );
  expect(post).toHaveBeenCalledOnce();
  expect(done).not.toHaveBeenCalled();
  expect(
    (screen.getByRole("button", { name: sales.draft }) as HTMLButtonElement)
      .disabled,
  ).toBe(true);
  fireEvent.change(price, { target: { value: "105" } });
  await waitFor(() =>
    expect(
      (screen.getByRole("button", { name: sales.draft }) as HTMLButtonElement)
        .disabled,
    ).toBe(false),
  );
  client.clear();
});

it("preserves the server's readable reason for a decision refusal", async () => {
  await expect(
    decisionResult(
      Promise.resolve({
        response: new Response(
          JSON.stringify({ detail: "Автор не может принять решение" }),
          { status: 403 },
        ),
      }),
    ),
  ).rejects.toMatchObject({
    status: 403,
    message: "Автор не может принять решение",
  });
  await expect(
    decisionResult(
      Promise.resolve({ response: new Response("upstream", { status: 502 }) }),
    ),
  ).rejects.toBeInstanceOf(DecisionError);
});
