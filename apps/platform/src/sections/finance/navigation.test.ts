import { expect, it } from "vitest";
import { restoreFinanceNavigation } from "./navigation";
const tabs=["pnl","unit","close"];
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
