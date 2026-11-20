import { render, screen } from "@testing-library/react";
import { expect, test } from "vitest";
import { bidForm, bidSettings, validBidForm } from "./BidRule";
import { TrialDiff } from "./TrialCandidates";

test("validates strategy targets, ranges and optional cutoffs", () => {
  const config = { ...bidForm(), min_bid: "70", max_bid: "145" };
  expect(validBidForm(config)).toBe(false);
  expect(validBidForm({ ...config, target_cpo: "123,45" })).toBe(true);
  expect(validBidForm({ ...config, strategy: "drr", target_drr_pct: "0" })).toBe(false);
  expect(validBidForm({ ...config, strategy: "position", position_min: "6" })).toBe(false);
  expect(validBidForm({ ...config, strategy: "position", daily_limit: "0" })).toBe(false);
  const body = bidSettings({ ...config, strategy: "drr", target_drr_pct: "10,5", campaign_ids: ["81"] });
  expect(body).toMatchObject({ target_drr_pct: "10.5", target_cpo: null, position_min: null,
    min_views: 300, min_clicks: 20, campaign_ids: ["81"], daily_limit: null, reject_spend: null });
  expect(bidForm(body)).toMatchObject({ target_drr_pct: "10.5", campaign_ids: ["81"], min_bid: "70" });
});

test("renders amounts in the MS2 comparison and the complete list of minus phrases", () => {
  const { rerender } = render(<TrialDiff item={{ kind: "ads_cluster_bid", before: { bid: "100.00" }, after: { bid: 80 } }} />);
  const row = screen.getByRole("row", { name: /Ставка.*100,00.*80,00/ });
  expect(row).toBeTruthy();
  rerender(<TrialDiff item={{ kind: "ads_minus", before: { norm_queries: ["старая фраза"] },
    after: { norm_queries: ["старая фраза", "новая фраза"] } }} />);
  expect(screen.getByText("старая фраза")).toBeTruthy();
  expect(screen.getByText("новая фраза")).toBeTruthy();
});
