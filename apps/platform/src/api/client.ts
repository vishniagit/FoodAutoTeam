import createClient from "openapi-fetch";
import type { paths } from "./schema";
// Future platform data must use this generated contract; P1 renders local fixtures.
// No live mutations or marketplace requests are made by the design laboratory.
export const api = createClient<paths>({
  baseUrl: "/api",
  credentials: "same-origin",
});
