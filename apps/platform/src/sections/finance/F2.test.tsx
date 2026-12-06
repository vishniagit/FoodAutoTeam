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
import { PayoutBankWarning, payoutTotals } from "./PayoutStatus";
import Closing from "./Closing";
import type { Me } from "../../shell/model";
import { f2 } from "./f2Copy";
vi.mock("../../api/client", () => ({ api: { GET: vi.fn(), POST: vi.fn() } }));
import { api } from "../../api/client";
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
  it("разделяет ожидание, несверенные и частичные выплаты", () => {
    const waiting = { state: "waiting", open_amount: "100.01", expected_on: "2026-12-05" };
    const unreconciled = { state: "unreconciled", open_amount: "300.03", expected_on: "2026-11-15" };
    expect(payoutTotals([waiting, unreconciled, { state: "partial", open_amount: "20.02" }])).toEqual({
      waiting: [waiting], waitingAmount: 100.01, unreconciled: [unreconciled], unreconciledAmount: 300.03,
      earliestUnreconciled: "2026-11-15",
    });
  });
  it("показывает путь к выписке при отсутствии банка", () => {
    const view = render(<PayoutBankWarning missing />);
    expect(screen.getByRole("status").textContent).toContain("Ожидаемые выплаты пока не подтверждены банковскими операциями из выписки");
    expect(screen.getByRole("link").getAttribute("href")).toBe("/finance?tab=expenses&expenseTab=imports#bank-statements");
    view.rerender(<PayoutBankWarning missing={false} />);
    expect(screen.queryByRole("status")).toBeNull();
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
      new FinanceError(409, "Месяц закрыт. Откройте корректировку", "Месяц закрыт. Откройте корректировку"),
    );
  });
  it("показывает открытие корректировки руководителю в закрытом месяце", async () => {
    (api.GET as unknown as import("vitest").Mock).mockResolvedValue({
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
        <Closing month="2026-10" me={{ roles: ["head"], permissions: ["finance.write"] } as Me} />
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
