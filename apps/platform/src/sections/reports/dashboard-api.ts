import { api } from "../../api/client";
import { response } from "../tables/shared";
import type { Period } from "./period-model";
/** All widget results, including individual failures, travel in this one request. */
export const loadDashboard = (id: string, period?: Period | null) =>
  response(
    api.POST("/v3/dashboards/{identity}/data", {
      params: { path: { identity: id } },
      body: { period },
    }),
  );
