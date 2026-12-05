import type { PurposeGroup } from "../../experience/SectionPurpose";
import { auditCopy } from "./audit-model";
import { c } from "./catalog-copy";
import { p } from "./copy";
import { matrix } from "./matrix-copy";

export const productTabs = {
  registry: p.registry, audit: auditCopy.registry, matching: p.matching,
  matrix: matrix.title, documents: c.documents, import: c.imports,
};
export type ProductTab = keyof typeof productTabs;
export const productGroups = [
  { purpose: "input", tabs: ["registry", "matching", "matrix", "documents", "import"] },
  { purpose: "report", tabs: ["audit"] },
] as const satisfies readonly PurposeGroup<ProductTab>[];


export function availableProductTabs(permissions: readonly string[]): ProductTab[] {
  return (Object.keys(productTabs) as ProductTab[]).filter(
    (tab) => tab !== "documents" || permissions.includes("compliance.read"),
  );
}
