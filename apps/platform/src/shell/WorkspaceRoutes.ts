import type { NavId } from "../ui/NavIcon";
import { loadWithRetry, lazyWithRetry as lazy } from "../ui/lazyWithRetry";
import { lazy as reactLazy, memo } from "react";

export const PeriodPicker = lazy(() => import("../ui/PeriodPicker"));

export const Team = lazy(() => import("../sections/team/Team"));

export const Commands = reactLazy(() =>
  loadWithRetry(() => import("./Commands")).then((m) => ({
    default: m.Commands,
  })),
);

export const Products = memo(lazy(() => import("../sections/products/Products")));

export const Finance = lazy(() => import("../sections/finance/Finance"));

export const Feedback = lazy(() => import("../sections/feedback/Feedback"));

export const Supply = lazy(() => import("../sections/supply/Supply"));

export const SettingsScreen = lazy(() => import("../sections/settings/Settings"));
export const PlatformGuide = lazy(() => import("../sections/settings/PlatformGuide"));

export const Sales = lazy(() => import("../sections/sales/Sales"));

export const Day = lazy(() => import("../sections/day/Day"));

export const Tasks = lazy(() => import("../sections/tasks/Tasks"));

export const TaskInspector = lazy(() => import("../sections/tasks/TaskInspector"));

export const TaskDetails = lazy(() => import("../sections/tasks/TaskDetails"));

export const Tables = lazy(() => import("../sections/tables/Tables"));

export const Insights = lazy(() => import("../sections/insights/Insights"));

export const Reports = lazy(() => import("../sections/reports/Reports"));

export const Factory = lazy(() => import("../sections/factory/Factory"));

export const Packaging = lazy(() => import("../sections/new-products/Packaging"));

export const NewProducts = lazy(() => import("../sections/new-products/NewProducts"));

export const Editor = lazy(() => import("../sections/editor/EditorModes"));

export const Autopilot = lazy(() => import("../sections/autopilot/Autopilot"));

export type Section = Exclude<NavId, "help">;

export type InstallEvent = Event & {
  prompt: () => Promise<void>;
  userChoice: Promise<{ outcome: string }>;
};
