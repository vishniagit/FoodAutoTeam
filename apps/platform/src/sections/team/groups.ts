import type { PurposeGroup } from "../../experience/SectionPurpose";
import type { Tab } from "./model";

export const teamGroups = [
  { purpose: "input", tabs: ["processes", "knowledge", "chats"] },
  { purpose: "report", tabs: ["people", "workload"] },
] as const satisfies readonly PurposeGroup<Tab>[];
