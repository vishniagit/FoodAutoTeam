import { expect, it } from "vitest";
import { restoreFinanceNavigation } from "./navigation";
const tabs=["pnl","unit","close"];
it("restores an explicit multi-month export period before remembered navigation",()=>{
  const saved=JSON.stringify({tab:"unit",months:["2026-08"]});
  expect(restoreFinanceNavigation(saved,new URLSearchParams("tab=pnl&months=2026-09,2026-10"),tabs)).toEqual({tab:"pnl",months:["2026-09","2026-10"]});
  expect(restoreFinanceNavigation(saved,new URLSearchParams("month=2026-07&months=2026-09,2026-10"),tabs).months).toEqual(["2026-07"]);
  expect(restoreFinanceNavigation(saved,new URLSearchParams("months=bad"),tabs).months).toEqual(["2026-08"]);
});
it("restores the finance tab and month on a plain sidebar return",()=>{
  const saved=JSON.stringify({tab:"unit",months:["2026-10"]});
  expect(restoreFinanceNavigation(saved,new URLSearchParams(),tabs)).toEqual({tab:"unit",months:["2026-10"]});
});
it("keeps explicit KPI and close-month destinations above remembered navigation",()=>{
  const saved=JSON.stringify({tab:"unit",months:["2026-10"]});
  expect(restoreFinanceNavigation(saved,new URLSearchParams("tab=close&month=2026-09"),tabs)).toEqual({tab:"close",months:["2026-09"]});
});
it("rejects malformed, unknown and obsolete navigation values",()=>{
  for(const saved of ["null","broken",JSON.stringify({tab:"removed",months:["bad"]})]){
    const state=restoreFinanceNavigation(saved,new URLSearchParams(),tabs);
    expect(state.tab).toBe("pnl");expect(state.months).toHaveLength(2);expect(state.months[0]).toMatch(/^\d{4}-\d{2}$/);
  }
});


it("orders the comparison months even on an older manually shared address", () => {
  const params = new URLSearchParams("tab=pnl&months=2026-10,2026-09");
  expect(restoreFinanceNavigation(null, params, tabs).months).toEqual(["2026-09", "2026-10"]);
});
