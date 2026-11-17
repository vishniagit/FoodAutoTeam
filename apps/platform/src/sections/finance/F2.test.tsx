import { describe, expect, it, vi, afterEach } from "vitest";
import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  moscowDate,
  lastMonth,
  response,
  FinanceError,
  validMonths,
  previousMonths,
} from "./model";
import { receiptDifference } from "./PayoutReconciliation";
import Closing from "./Closing";
import type { Me } from "../../shell/model";
import { f2 } from "./f2Copy";
vi.mock("../../api/client", () => ({ api: { GET: vi.fn(), POST: vi.fn() } }));
import { api } from "../../api/client";
const mockApi = api as unknown as Record<"GET" | "POST", (...args: unknown[]) => Promise<unknown>>;
afterEach(() => vi.clearAllMocks());
describe("F2: период и денежные решения", () => {
  it("выбирает предыдущий месяц в Москве на границе UTC", () => {
    expect(moscowDate(new Date("2026-10-31T21:01:00Z"))).toBe("2026-11-01");
    expect(lastMonth(new Date("2026-10-31T21:01:00Z"))).toBe("2026-10");
    expect(lastMonth(new Date("2026-12-31T21:01:00Z"))).toBe("2026-12");
    expect(validMonths(previousMonths("2026-12", 12))).toBe(true);
  });
  it("показывает разницу до копейки с учётом предыдущих поступлений", () => {
    expect(receiptDifference("1000.01", "600.00", "400.01")).toBe("0.00");
    expect(receiptDifference("1000.01", "0.00", "600.00")).toBe("-400.01");
    expect(
      receiptDifference("9999999999999999.99", "0.00", "9999999999999999.98"),
    ).toBe("-0.01");
    expect(receiptDifference(null, "0.00", "1.00")).toBeNull();
  });
  it("сохраняет понятную причину конфликта сервера", async () => {
    await expect(
      response(
        Promise.resolve({
          response: new Response(null, { status: 409 }),
          error: { detail: "Месяц закрыт. Откройте корректировку" },
        }),
      ),
    ).rejects.toEqual(
      new FinanceError(409, "Месяц закрыт. Откройте корректировку"),
    );
  });
  it("показывает открытие корректировки руководителю в закрытом месяце", async () => {
    vi.mocked(mockApi.GET).mockResolvedValue({
      response: new Response(),
      data: {
        month: "2026-10",
        version: 1,
        source_hash: "a".repeat(64),
        status: "closed",
        steps: [],
        can_close: false,
      },
    } as never);
    render(
      <QueryClientProvider
        client={
          new QueryClient({ defaultOptions: { queries: { retry: false } } })
        }
      >
        <Closing month="2026-10" me={{ roles: ["head"] } as Me} go={() => {}} />
      </QueryClientProvider>,
    );
    expect(
      (
        (await screen.findByRole("button", {
          name: f2.reopen,
        })) as HTMLButtonElement
      ).disabled,
    ).toBe(false);
  });
});
