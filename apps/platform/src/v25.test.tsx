import { describe, expect, it } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { elapsed, newlyFinished, onResultPage, stateText, type JobItem } from "./shell/jobs-model";
import { SkipLink } from "./shell/SkipLink";
import { weekChange } from "./sections/marketing/week-model";
import { attentionLevel, syncProblem } from "./sections/day/model";
import { describeAnomaly } from "./sections/ai/anomaly-model";
import { columnKind, isMeasure } from "./ui/table-meta";
import { monthName, v25 } from "./i18n/v25";
import { Kpi } from "./ui/primitives";
import { overflowTabs } from "./ui/section-tabs-model";
import { actorLabel, ff } from "./sections/supply/fulfillment-copy";

const job = (over: Partial<JobItem>): JobItem => ({
  id: "j", source: "ai", code: "day_summary", label: "ИИ пишет сводку дня", result_title: "Сводка дня",
  status: "queued", created_at: "2026-11-18T10:00:00Z", started_at: null, finished_at: null,
  error: null, note: null, href: null, page: "/home", notice_id: null, ...over,
});
const at = new Date("2026-11-18T10:01:05Z").getTime();

describe("V25 background queue model", () => {
  it("says what state a job is in, with elapsed time", () => {
    expect(elapsed(45_000)).toBe("45 с");
    expect(elapsed(125_000)).toBe("2:05");
    expect(elapsed(3_900_000)).toBe("1 ч 05 мин");
    expect(stateText(job({}), at)).toBe("В очереди · 1:05");
    expect(stateText(job({ status: "running", started_at: "2026-11-18T10:00:45Z" }), at)).toBe("Идёт · 20 с");
    expect(stateText(job({ status: "done", finished_at: "2026-11-18T10:00:21Z" }), at)).toBe("Готово · за 21 с");
    expect(stateText(job({ status: "failed" }), at)).toBe("Ошибка");
  });
  it("finds jobs that finished since the previous poll", () => {
    const before = [job({ status: "running" }), job({ id: "old", status: "done" })];
    const after = [job({ status: "done" }), job({ id: "old", status: "done" })];
    expect(newlyFinished(undefined, after)).toEqual([]);
    expect(newlyFinished(before, after).map((j) => j.id)).toEqual(["j"]);
  });
  it("knows whether the person is on the result page", () => {
    expect(onResultPage(job({}), { pathname: "/home", search: "" })).toBe(true);
    expect(onResultPage(job({ page: "/insights?tab=anomalies" }), { pathname: "/insights", search: "?tab=changes" })).toBe(false);
    expect(onResultPage(job({ page: "/tables/t1" }), { pathname: "/tables/t1", search: "" })).toBe(true);
    expect(onResultPage(job({ page: null }), { pathname: "/home", search: "" })).toBe(false);
  });
});

describe("V25 «Мой день»", () => {
  it("names the profit month and why it is preliminary", () => {
    expect(monthName("2026-10", new Date("2026-11-18"))).toBe("октябрь");
    expect(monthName("2025-12", new Date("2026-11-18"))).toBe("декабрь 2025");
    expect(v25.profitPeriod("2026-10")).toMatch(/^за октябрь/);
    expect(v25.profitPreliminary("Месяц не закрыт: подтвердите налоговый режим")).toBe("Предварительно: месяц не закрыт");
    expect(v25.profitPreliminary("Месяц не закрыт: месяц ещё не завершён; отчёт предварительный")).toBe("Предварительно: месяц ещё идёт");
  });
  it("colours only what needs action", () => {
    expect(attentionLevel("stock")).toBe("critical");
    expect(attentionLevel("sales")).toBe("serious");
    expect(attentionLevel("cost")).toBeUndefined();
    const now = new Date("2026-11-18T12:00:00Z").getTime();
    expect(syncProblem({ last_success_at: "2026-11-18T08:00:00Z", failing: ["заказов"] }, now)).toBe("ошибка загрузки заказов");
    expect(syncProblem({ last_success_at: "2026-11-16T08:00:00Z" }, now)).toBe("больше суток без обновления");
    expect(syncProblem({ last_success_at: "2026-11-18T08:00:00Z" }, now)).toBeNull();
    const base = { kind: "spike", object: "Батончик · wb", value: "1", expected: "10", day: "2026-11-17", href: "/sales" };
    expect(describeAnomaly({ ...base, metric: "units", z: -6 }, true).attention).toBe("critical");
    expect(describeAnomaly({ ...base, metric: "units", z: -3 }, true).attention).toBe("serious");
    expect(describeAnomaly({ ...base, metric: "units", value: "40", z: 6 }, true).attention).toBeUndefined();
    expect(describeAnomaly({ ...base, kind: "stockout", metric: "stock", value: "0", expected: "83" }, false).attention).toBe("critical");
  });
  it("marks a loss with an icon and a word, not colour alone", () => {
    const { container } = render(
      <Kpi label="Прибыль до налогов" note="за октябрь" value="−120 000 ₽" attention={{ level: "critical", label: "Убыток" }} />,
    );
    expect(container.querySelector(".card.kpi")?.getAttribute("data-attention")).toBe("critical");
    expect(screen.getByText("Убыток за октябрь").closest(".attention-mark")?.querySelector("svg")).not.toBeNull();
  });
  it("describes the change of ad spend to the previous week", () => {
    const week = { previous_since: "2026-10-31", previous_until: "2026-11-06" };
    expect(weekChange({ ...week, change_pct: "12.5", previous_total: "100" })).toMatch(/^↑ \+12,5 % к 31\.10–06\.11$/);
    expect(weekChange({ ...week, change_pct: "-40", previous_total: "100" })).toMatch(/^↓ −40 % к/);
    expect(weekChange({ ...week, change_pct: null, previous_total: "0" })).toMatch(/расходов не было/);
  });
});

describe("V25 shared table: report measures are numbers", () => {
  it("right-aligns a column of measures without an accessor", () => {
    expect(isMeasure({ value: "3340", complete: true })).toBe(true);
    expect(isMeasure({ value: null })).toBe(false);
    expect(isMeasure("3340")).toBe(false);
    expect(columnKind({ id: "current" }, "current", "Выбранный период", { value: "3340" })).toBe("number");
  });
});

describe("V25 skip link", () => {
  it("moves focus to the content and does not stay focused", () => {
    render(
      <>
        <SkipLink>К содержимому</SkipLink>
        <main id="content" tabIndex={-1}>
          <button>Кнопка</button>
        </main>
      </>,
    );
    const link = screen.getByText("К содержимому");
    link.focus();
    fireEvent.click(link);
    expect(document.activeElement?.id).toBe("content");
    link.focus();
    fireEvent.pointerDown(screen.getByText("Кнопка"));
    expect(document.activeElement).not.toBe(link);
  });
});

describe("R25 follow-ups", () => {
  it("moves the last section tabs into «Ещё» but never the active one", () => {
    const order = ["replenishment", "stock", "warehouse", "fulfillment", "marketplace", "stuck", "turnover"];
    const widths = new Map(order.map((value) => [value, 140]));
    expect(overflowTabs(order, widths, "stock", 2000, 8, 96)).toEqual([]);
    expect(overflowTabs(order, widths, "stock", 800, 8, 96)).toEqual(["marketplace", "stuck", "turnover"]);
    expect(overflowTabs(order, widths, "turnover", 800, 8, 96)).toEqual(["fulfillment", "marketplace", "stuck"]);
    expect(overflowTabs(order, widths, "stock", 0, 8, 96)).toEqual([]);
  });
  it("says «ИИ», not «Claude», on the fulfilment matching screen", () => {
    expect(JSON.stringify(ff)).not.toMatch(/Claude/);
    expect(actorLabel("Claude по поручению владельца")).toBe("ИИ по поручению владельца");
    expect(actorLabel("Claude: точное соответствие в файле владельца")).toBe("ИИ: точное соответствие в файле владельца");
    expect(actorLabel("Мария")).toBe("Мария");
  });
});
