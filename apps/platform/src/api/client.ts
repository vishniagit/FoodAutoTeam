import createClient from "openapi-fetch";
import type { paths } from "./schema";
import { resilientFetch } from "./resilience";
export const api = createClient<paths>({
  baseUrl: "/api",
  credentials: "same-origin",
  fetch: resilientFetch,
});
api.use({
  onResponse({ response, request }) {
    if (
      (response.status === 401 || response.status === 403) &&
      !new URL(request.url).pathname.includes("/auth/")
    ) {
      const sessionRejected = new URL(request.url).pathname === "/api/v3/me";
      window.dispatchEvent(
        new CustomEvent("platform:auth-check", {
          detail: sessionRejected ? 401 : response.status,
        }),
      );
    }
  },
});
