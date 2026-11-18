import { expect, it } from "vitest";
import { galleryItems, productQuery, queue, queuePosition, type ImageJob } from "./images-model";

const job = (id: string, status: ImageJob["status"], created_at: string) =>
  ({ id, status, created_at, sku_id: "s", message: "", asset_id: null, image_url: null, error: null, saved: false }) as ImageJob;

it("numbers the queue after the running job, oldest first", () => {
  const items = [
    job("late", "queued", "2026-11-18T10:05:00Z"),
    job("run", "running", "2026-11-18T10:00:00Z"),
    job("early", "queued", "2026-11-18T10:01:00Z"),
    job("done", "done", "2026-11-18T09:00:00Z"),
  ];
  expect(queue(items).map((e) => [e.job.id, e.position])).toEqual([
    ["run", 0],
    ["early", 1],
    ["late", 2],
  ]);
  expect(queuePosition(items, "late")).toBe(2);
  expect(queuePosition(items, "done")).toBeNull();
  expect(queue([job("only", "queued", "")]).map((e) => e.position)).toEqual([1]);
  expect(galleryItems(items).map((j) => j.id)).toEqual(["done"]);
});

it("maps picker filters to the products query", () => {
  expect(productQuery("all", "all")).toEqual({ without_images: false, recent: false, category: "" });
  expect(productQuery("without", "Зефир")).toEqual({ without_images: true, recent: false, category: "Зефир" });
  expect(productQuery("recent", "all").recent).toBe(true);
});
