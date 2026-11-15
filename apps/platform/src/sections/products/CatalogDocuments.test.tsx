import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { expect, test, vi } from "vitest";
import type { Me } from "../../shell/model";
import { CatalogDocuments } from "./CatalogDocuments";

vi.mock("@tanstack/react-query", async (original) => ({
  ...(await original<typeof import("@tanstack/react-query")>()),
  useQuery: () => ({
    isPending: false, error: null,
    data: { has_more: false, items: [
      "https://example.test/document.pdf", "/api/attachments/123-ab/download",
      "data:text/html,unsafe", "http://example.test/document.pdf", "https://user:secret@example.test/a",
    ].map((file_ref, id) => ({ id: String(id), sku_id: "sku", sku_name: "Товар", kind: "certificate",
      number: String(id), valid_from: "2026-01-01", valid_until: "2026-12-31", days_remaining: 30,
      revision: "1", file_ref })) },
  }),
}));

test("document links preserve authenticated attachments and reject unsafe stored URLs", () => {
  render(<QueryClientProvider client={new QueryClient()}>
    <CatalogDocuments me={{ permissions: ["compliance.read"] } as unknown as Me} />
  </QueryClientProvider>);
  expect(screen.getAllByRole("link").map((link) => link.getAttribute("href"))).toEqual([
    "https://example.test/document.pdf", "/api/attachments/123-ab/download",
  ]);
});
