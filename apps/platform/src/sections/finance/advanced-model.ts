export type ScenarioKind = "economics" | "procurement" | "launch";
export const scenarioFields: Record<ScenarioKind, readonly string[]> = {
  economics: [
    "price",
    "fees_pct",
    "ads_pct",
    "target_margin_pct",
    "logistics",
    "fulfillment",
    "other_per_unit",
    "units",
    "overhead",
  ],
  procurement: [
    "daily_demand",
    "available",
    "reserved",
    "lead_days",
    "safety_days",
    "shelf_life_days",
    "moq",
    "pack_units",
    "budget",
  ],
  launch: [
    "batch_units",
    "moq",
    "monthly_units",
    "contribution_per_unit",
    "setup_cost",
    "freight",
    "working_capital",
  ],
};
const integerFields = new Set([
  "units",
  "available",
  "reserved",
  "lead_days",
  "safety_days",
  "shelf_life_days",
  "moq",
  "pack_units",
  "batch_units",
  "monthly_units",
]);
export function parseScenario(
  kind: ScenarioKind,
  values: Record<string, string>,
): Record<string, string | number> | null {
  const result: Record<string, string | number> = {};
  for (const name of scenarioFields[kind]) {
    const clean = (values[name] || "").trim().replace(",", ".");
    if (integerFields.has(name)) {
      if (!/^\d{1,8}$/.test(clean) || !Number.isSafeInteger(Number(clean)))
        return null;
      result[name] = Number(clean);
    } else {
      if (!/^-?\d{1,10}(\.\d{1,6})?$/.test(clean)) return null;
      result[name] = clean;
    }
  }
  return result;
}
export function previewMatches(
  preview: { fingerprint?: unknown } | null,
  body: unknown,
) {
  return preview?.fingerprint === JSON.stringify(body);
}
