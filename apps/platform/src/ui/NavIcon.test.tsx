import { cleanup, fireEvent, render, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { NavIcon } from "./NavIcon";
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
it("keeps lucide when a G6 file is missing, fades a local srcset in, and recovers on image error", async () => {
  const fetcher = vi
    .fn()
    .mockResolvedValue(
      new Response(
        JSON.stringify({
          tasks: {
            src: "/nav-icons/tasks.webp",
            src2x: "/nav-icons/tasks@2x.webp",
          },
          help: { src: "https://external.invalid/help.webp" },
        }),
        { headers: { "Content-Type": "application/json" } },
      ),
    );
  vi.stubGlobal("fetch", fetcher);
  const { container } = render(
    <>
      <NavIcon id="tasks" appearance="illustrated" />
      <NavIcon id="products" size={24} appearance="illustrated" />
      <NavIcon id="help" appearance="illustrated" />
    </>,
  );
  await waitFor(() => expect(container.querySelector("img")).not.toBeNull());
  const img = container.querySelector("img")!;
  expect(img.alt).toBe("");
  expect(img.getAttribute("srcset")).toBe(
    "/nav-icons/tasks.webp 1x, /nav-icons/tasks@2x.webp 2x",
  );
  expect(img.getAttribute("decoding")).toBe("async");
  expect(container.querySelectorAll("svg")).toHaveLength(3);
  fireEvent.load(img);
  expect(container.querySelectorAll("svg")).toHaveLength(2);
  fireEvent.error(img);
  expect(container.querySelector("img")).toBeNull();
  expect(container.querySelectorAll("svg")).toHaveLength(3);
  expect(fetcher).toHaveBeenCalledTimes(1);
});

it("uses the consistent local outline icon by default without requesting a manifest", () => {
  const fetcher = vi.fn();
  vi.stubGlobal("fetch", fetcher);
  const { container } = render(<NavIcon id="home" />);
  expect(container.querySelector(".nav-icon")?.getAttribute("data-appearance")).toBe("outline");
  expect(container.querySelector("svg")).not.toBeNull();
  expect(container.querySelector("img")).toBeNull();
  expect(fetcher).not.toHaveBeenCalled();
});


it("uses a distinct outline icon for SEO and analytics without loading old image assets", () => {
  const fetcher = vi.fn();
  vi.stubGlobal("fetch", fetcher);
  const { container } = render(<><NavIcon id="seo" /><NavIcon id="insights" /><NavIcon id="new-products" /></>);
  const icons = Array.from(container.querySelectorAll("svg"));
  expect(icons).toHaveLength(3);
  expect(new Set(icons.map(icon => icon.getAttribute("class"))).size).toBe(3);
  expect(container.querySelector("img")).toBeNull();
  expect(fetcher).not.toHaveBeenCalled();
});
