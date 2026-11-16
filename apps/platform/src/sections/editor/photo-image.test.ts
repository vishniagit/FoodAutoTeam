import { afterEach, describe, expect, it, vi } from "vitest";
import {
  isEditorMessage,
  MAX_INPUT,
  MAX_UPLOAD,
  normalizePhoto,
  PHOTOCRAFT_CHANNEL,
  photoHref,
} from "./photo-image";
import { photoCopy as t } from "./photo-copy";
afterEach(() => vi.restoreAllMocks());
const frame = {} as Window;
const message = (data: object, overrides = {}) =>
  ({
    data: { channel: PHOTOCRAFT_CHANNEL, documentId: "doc", ...data },
    origin: "https://platform.test",
    source: frame,
    ...overrides,
  }) as MessageEvent;
const check = (event: MessageEvent) =>
  isEditorMessage(event, frame, "https://platform.test", "doc");
describe("PhotoCraft message boundary", () => {
  it("accepts only the current same-origin iframe and current document", () => {
    expect(check(message({ type: "ready", documentId: null }))).toBe(true);
    expect(check(message({ type: "delivered" }))).toBe(true);
    for (const changes of [
      { origin: "https://foreign.test" },
      { source: {} },
      { source: null },
    ])
      expect(check(message({ type: "ready" }, changes))).toBe(false);
    for (const changes of [
      { channel: "foreign" },
      { documentId: "old" },
      { type: "unknown" },
    ])
      expect(check(message({ type: "delivered", ...changes }))).toBe(false);
    expect(
      isEditorMessage(
        message({ type: "ready" }),
        null,
        "https://platform.test",
        "doc",
      ),
    ).toBe(false);
  });
  it("checks export mime, nonempty byte buffer and input limit before decoding", () => {
    expect(
      check(
        message({
          type: "export",
          mime: "image/png",
          bytes: new ArrayBuffer(128),
        }),
      ),
    ).toBe(true);
    for (const bytes of [
      new ArrayBuffer(0),
      new ArrayBuffer(MAX_INPUT + 1),
      [1, 2, 3],
      "data",
    ])
      expect(check(message({ type: "export", mime: "image/png", bytes }))).toBe(
        false,
      );
    expect(
      check(
        message({
          type: "export",
          mime: "image/svg+xml",
          bytes: new ArrayBuffer(128),
        }),
      ),
    ).toBe(false);
  });
});
function bitmap(width = 4000, height = 3000, outputSize = 100) {
  const close = vi.fn();
  vi.stubGlobal(
    "createImageBitmap",
    vi.fn().mockResolvedValue({ width, height, close }),
  );
  const draw = vi.fn();
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({
    drawImage: draw,
  } as unknown as CanvasRenderingContext2D);
  vi.spyOn(HTMLCanvasElement.prototype, "toDataURL").mockReturnValue(
    "data:image/png;base64,prepared",
  );
  vi.spyOn(HTMLCanvasElement.prototype, "toBlob").mockImplementation(
    (callback) =>
      callback({
        size: outputSize,
        arrayBuffer: async () => new ArrayBuffer(outputSize),
      } as Blob),
  );
  return { close, draw };
}
const input = (type = "image/jpeg", size = 128) => ({ type, size }) as Blob;
describe("photo normalization", () => {
  it("downscales to 2000px, outputs PNG, and releases the source bitmap", async () => {
    const { close, draw } = bitmap();
    const result = await normalizePhoto(input());
    expect([result.width, result.height, result.bytes.byteLength]).toEqual([
      2000, 1500, 100,
    ]);
    expect(result.png).toMatch(/^data:image\/png/);
    expect(draw).toHaveBeenCalled();
    expect(close).toHaveBeenCalledOnce();
  });
  it("does not enlarge small photos", async () => {
    bitmap(128, 64);
    expect(await normalizePhoto(input())).toMatchObject({
      width: 128,
      height: 64,
    });
  });
  it("rejects unsupported formats, oversized input, tiny or elongated images and large PNG", async () => {
    await expect(normalizePhoto(input("image/svg+xml"))).rejects.toThrow(
      t.uploadError,
    );
    await expect(
      normalizePhoto(input("image/png", MAX_INPUT + 1)),
    ).rejects.toThrow(t.uploadError);
    let mocked = bitmap(31, 128);
    await expect(normalizePhoto(input())).rejects.toThrow(t.small);
    expect(mocked.close).toHaveBeenCalled();
    mocked = bitmap(64, 20000);
    await expect(normalizePhoto(input())).rejects.toThrow(t.narrow);
    expect(mocked.close).toHaveBeenCalled();
    mocked = bitmap(2000, 2000, MAX_UPLOAD + 1);
    await expect(normalizePhoto(input())).rejects.toThrow(t.large);
    expect(mocked.close).toHaveBeenCalled();
  });
});
it("encodes SKU and asset deep links", () => {
  const url = new URL(
    photoHref("sku & 1", "photo/?1"),
    "https://platform.test",
  );
  expect(Object.fromEntries(url.searchParams)).toEqual({
    mode: "photo",
    sku: "sku & 1",
    asset: "photo/?1",
  });
});
