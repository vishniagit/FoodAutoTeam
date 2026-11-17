import { afterEach, beforeEach, expect, it, vi } from "vitest";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import Attachments, {
  FileAttachments,
  validFile,
  chatFileTypes,
} from "./Attachments";
import { api } from "../api/client";
// Keep Vitest mock inference bounded for the generated generic API client.
const mockApi = api as unknown as Record<"GET" | "POST" | "PUT" | "PATCH" | "DELETE", (...args: unknown[]) => Promise<unknown>>;
import { p22 as t } from "../i18n/p22";
vi.mock("../api/client", () => ({
  api: { GET: vi.fn(), POST: vi.fn(), DELETE: vi.fn() },
}));
afterEach(() => {
  cleanup();
  vi.resetAllMocks();
});
beforeEach(() => {
  vi.stubGlobal("URL", URL);
});
function wrap(node: React.ReactNode) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  render(<QueryClientProvider client={client}>{node}</QueryClientProvider>);
  return client;
}
it("enforces format and size, with office documents available only for chats", () => {
  expect(validFile(new File(["ok"], "a.txt", { type: "text/plain" }))).toBe(
    true,
  );
  expect(validFile(new File([""], "a.txt", { type: "text/plain" }))).toBe(
    false,
  );
  expect(validFile(new File(["bad"], "a.svg", { type: "image/svg+xml" }))).toBe(
    false,
  );
  expect(validFile(new File(["bad"], "a.png", { type: "text/plain" }))).toBe(
    false,
  );
  expect(
    validFile(
      new File(["a".repeat(5 * 1024 * 1024 + 1)], "a.txt", {
        type: "text/plain",
      }),
    ),
  ).toBe(false);
  const office = new File(["data"], "report.xlsx", {
    type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
  });
  expect(validFile(office)).toBe(false);
  expect(validFile(office, chatFileTypes)).toBe(true);
});
it("uses the refreshed CAS version for every file in a single drop", async () => {
  let version = 1;
  const uploaded: string[] = [];
  vi.mocked(mockApi.GET).mockImplementation(
    async () =>
      ({
        data: {
          object_version: version,
          can_upload: true,
          max_bytes: 5 * 1024 * 1024,
          types: { "text/plain": [".txt"] },
          attachments: [],
        },
        response: new Response(),
      }) as never,
  );
  vi.mocked(mockApi.POST).mockImplementation(async (_path, options) => {
    expect(
      (options as { body: { object_version: number } }).body.object_version,
    ).toBe(version);
    uploaded.push("next");
    version++;
    return { data: { parent_version: version }, response: new Response() };
  });
  const client = wrap(<Attachments objectType="task" objectId="one" />);
  const input = await screen.findByLabelText(t.add);
  fireEvent.change(input, {
    target: {
      files: [
        new File(["one"], "one.txt", { type: "text/plain" }),
        new File(["two"], "two.txt", { type: "text/plain" }),
      ],
    },
  });
  await waitFor(() => expect(uploaded).toHaveLength(2));
  client.clear();
});
it("does not offer upload or delete for a reader", () => {
  wrap(
    <FileAttachments
      files={[
        {
          id: "one",
          file_name: "shared.txt",
          mime_type: "text/plain",
          size: 20,
          can_delete: false,
        },
      ]}
      download={async () => new Blob()}
    />,
  );
  expect(screen.queryByLabelText(t.add)).toBeNull();
  expect(screen.queryByRole("button", { name: t.remove })).toBeNull();
  expect(screen.getByRole("button", { name: t.download })).toBeTruthy();
});
it("prevents a mixed drop from uploading anything if one file is invalid", async () => {
  const upload = vi.fn();
  wrap(
    <FileAttachments
      files={[]}
      upload={upload}
      download={async () => new Blob()}
    />,
  );
  fireEvent.drop(screen.getByLabelText(t.add).closest("label")!, {
    dataTransfer: {
      files: [
        new File(["ok"], "a.txt", { type: "text/plain" }),
        new File(["bad"], "a.exe", { type: "application/octet-stream" }),
      ],
    },
  });
  expect((await screen.findByRole("alert")).textContent).toContain(t.invalid);
  expect(upload).not.toHaveBeenCalled();
});
