import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { AnalysisCards, notable, type Analysis } from "./Analyses";
import { analysisCopy } from "./analyses-copy";
vi.mock("../../experience/Navigation", () => ({
  DrillLink: ({
    href,
    children,
  }: {
    href: string;
    children: React.ReactNode;
  }) => <a href={href}>{children}</a>,
}));
const row = (id: string, status: Analysis["status"] = "ok"): Analysis => ({
  id,
  title: id,
  question: "Какие товары нестабильны",
  answer: "A: 3 товара",
  numbers: [],
  href: `/sales?tab=${id}&period=2026-10-01:2026-10-31&provider=wb`,
  status,
  basis: "01.10.2026–31.10.2026 · WB · неполные данные",
  reason: "Мало истории",
});
describe("A7 analysis cards", () => {
  it("uses supplied destinations and preserves periods and providers", () => {
    render(<AnalysisCards items={[row("abc")]} />);
    expect(screen.getAllByRole("link")[0].getAttribute("href")).toContain(
      "provider=wb",
    );
    expect(screen.getByText("A: 3 товара")).toBeTruthy();
    expect(screen.getByText(/01.10.2026/)).toBeTruthy();
  });
  it("explains partial and unavailable and offers the competitor action", () => {
    render(
      <AnalysisCards
        items={[
          row("seasonality", "partial"),
          row("competition", "unavailable"),
        ]}
      />,
    );
    expect(screen.getByText(`Частично: ${analysisCopy.partialPlain}`)).toBeTruthy();
    expect(screen.getByText(`Нет данных: ${analysisCopy.noCompetitors}`)).toBeTruthy();
    // The method text moves into «Как считается».
    expect(screen.getAllByText("Мало истории")).toHaveLength(2);
    expect(screen.getByText("Загрузить конкурентов →")).toBeTruthy();
  });
  it("does not recreate cards omitted by source authorization", () => {
    render(<AnalysisCards items={[row("buyout")]} />);
    expect(screen.queryByText("margin")).toBeNull();
    // «Открыть анализ» plus one practical action.
    expect(screen.getAllByRole("link")).toHaveLength(2);
  });
  it("uses a plain question and a why line instead of jargon", () => {
    render(<AnalysisCards items={[row("abc")]} />);
    expect(screen.getByText("Какие товары приносят основную выручку")).toBeTruthy();
    expect(screen.getByText(analysisCopy.how)).toBeTruthy();
  });
  it("selects three actionable answers without mutating the response", () => {
    const items = [
      row("abc"),
      {
        ...row("forecast"),
        numbers: [{ label: "Закончатся", value: "7", unit: "" }],
      },
      row("ads", "unavailable"),
      row("buyout"),
    ];
    expect(notable(items).map((r) => r.id)).toEqual([
      "forecast",
      "abc",
      "buyout",
    ]);
    expect(items[0].id).toBe("abc");
  });
});
