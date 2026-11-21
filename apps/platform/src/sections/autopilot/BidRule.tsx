import type { CalcValue } from "../settings/calculation-model";
import type { components } from "../../api/schema";
import { Checkbox, Input, Select } from "../../ui/primitives";
import { decimal } from "./model";
import { bidCopy as c } from "../ads-search/copy";

type Settings = components["schemas"]["BidSettings"];
type Strategy = Settings["strategy"];

const defaults = {
  window_days: "7",
  min_bid: "",
  max_bid: "",
  min_views: "300",
  min_clicks: "20",
  target_cpo: "",
  target_drr_pct: "",
  position_min: "1",
  position_max: "5",
  reject_spend: "",
  daily_limit: "",
};
type NumericField = keyof typeof defaults;
export type BidForm = typeof defaults & { strategy: Strategy; campaign_ids: string[] };

export function bidForm(saved?: Settings | null, organization: Record<string, CalcValue> = {}): BidForm {
  const values = { ...defaults };
  for (const key of Object.keys(values) as NumericField[]) {
    values[key] = String(saved ? saved[key] ?? defaults[key] : organization[`ads.${key}`] ?? defaults[key]);
  }
  return { ...values, strategy: saved?.strategy ?? "cpo", campaign_ids: saved?.campaign_ids ?? [] };
}

function integral(value: string, min: number, max: number) {
  return /^\d+$/.test(value) && Number(value) >= min && Number(value) <= max;
}

const exact = (value: string) => value.replace(",", ".");

export function validBidForm(form: BidForm) {
  const { strategy, min_bid, max_bid, min_views, min_clicks, window_days, reject_spend, daily_limit } = form;
  return integral(min_bid, 1, 1e9) && integral(max_bid, Number(min_bid), 1e9) &&
    integral(min_views, 1, 1e8) && integral(min_clicks, 1, 1e8) && integral(window_days, 1, 30) &&
    (!reject_spend || decimal(exact(reject_spend), 1e9)) && (!daily_limit || decimal(exact(daily_limit), 1e9)) &&
    (strategy === "cpo" ? decimal(exact(form.target_cpo), 1e9) :
     strategy === "drr" ? decimal(exact(form.target_drr_pct), 100) :
     integral(form.position_min, 1, 1000) && integral(form.position_max, Number(form.position_min), 1000));
}

export function bidSettings(form: BidForm): Settings {
  return {
    strategy: form.strategy,
    campaign_ids: form.campaign_ids,
    window_days: Number(form.window_days),
    min_bid: Number(form.min_bid),
    max_bid: Number(form.max_bid),
    min_views: Number(form.min_views),
    min_clicks: Number(form.min_clicks),
    target_cpo: form.strategy === "cpo" ? exact(form.target_cpo) : null,
    target_drr_pct: form.strategy === "drr" ? exact(form.target_drr_pct) : null,
    position_min: form.strategy === "position" ? Number(form.position_min) : null,
    position_max: form.strategy === "position" ? Number(form.position_max) : null,
    reject_spend: form.reject_spend ? exact(form.reject_spend) : null,
    daily_limit: form.daily_limit ? exact(form.daily_limit) : null,
  };
}

export function BidRule({ form, change, campaigns }: {
  form: BidForm; change: (value: BidForm) => void; campaigns: string[];
}) {
  const field = (key: NumericField, inputMode: "numeric" | "decimal", required = true) =>
    <Input label={c.fields[key]} inputMode={inputMode} value={form[key]} required={required}
      onChange={event => change({ ...form, [key]: event.target.value })} />;
  const options = [...new Set([...campaigns, ...form.campaign_ids])];
  return <>
    <Select label={c.strategy} value={form.strategy}
      onChange={strategy => change({ ...form, strategy: strategy as Strategy })}
      options={Object.entries(c.strategies).map(([value, label]) => ({ value, label }))} />
    {form.strategy === "cpo" && field("target_cpo", "decimal")}
    {form.strategy === "drr" && <>{field("target_drr_pct", "decimal")}<p className="small muted">{c.drrHint}</p></>}
    {form.strategy === "position" && <>
      <div className="autopilot-bid-fields">{field("position_min", "numeric")}{field("position_max", "numeric")}</div>
      <p className="small muted">{c.positionHint}</p>
    </>}
    <fieldset className="autopilot-scope">
      <legend>{c.campaigns}</legend>
      <Checkbox label={c.allCampaigns} checked={!form.campaign_ids.length} showLabel
        onChange={() => change({ ...form, campaign_ids: [] })} />
      {options.length > 0 && <div className="autopilot-options">
        {options.map(id => <Checkbox key={id} label={c.campaign(id)} showLabel
          checked={form.campaign_ids.includes(id)} onChange={checked => change({ ...form, campaign_ids: checked ?
            [...form.campaign_ids, id] : form.campaign_ids.filter(value => value !== id) })} />)}
      </div>}
      {!options.length && <p className="small muted">{c.noCampaigns}</p>}
    </fieldset>
    <div className="autopilot-bid-fields">{field("min_bid", "numeric")}{field("max_bid", "numeric")}</div>
    {field("window_days", "numeric")}
    <div className="autopilot-bid-fields">{field("min_views", "numeric")}{field("min_clicks", "numeric")}</div>
    <p className="small muted">{c.volumeHint}</p>
    {field("reject_spend", "decimal", false)}
    <p className="small muted">{c.rejectHint}</p>
    {field("daily_limit", "decimal", false)}
    <p className="small muted">{c.dailyHint}</p>
  </>;
}
