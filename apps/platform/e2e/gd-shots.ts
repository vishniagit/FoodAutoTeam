import { execFileSync } from "node:child_process";
import { mkdirSync, rmSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import type { Locator, Page } from "@playwright/test";

const root = fileURLToPath(new URL("../../..", import.meta.url));

export async function captureInstruction(
  page: Page,
  target: Locator,
  id: string,
) {
  const output = process.env.GD_SHOTS;
  if (!output) return;
  if (!/^[a-z-]+$/.test(id)) throw new Error("Invalid screenshot ID: " + id);
  mkdirSync(output, { recursive: true });
  const png = join(process.env.TMPDIR!, id + ".png");
  await target.scrollIntoViewIfNeeded();
  await target.evaluate((element) =>
    element.setAttribute("data-gd-highlight", ""),
  );
  const style = await page.addStyleTag({
    content:
      "[data-gd-highlight] { outline: 3px solid #c02e19 !important; outline-offset: 3px !important; }",
  });
  try {
    await page.screenshot({ path: png, animations: "disabled", caret: "hide" });
    execFileSync(join(root, ".venv/bin/python"), [
      "-c",
      `
from pathlib import Path
from PIL import Image
from io import BytesIO
import sys
with Image.open(sys.argv[1]) as image:
    assert image.size == (1440, 900), image.size
    for quality in (85, 78, 68, 55, 42):
        buffer = BytesIO()
        image.save(buffer, "WEBP", quality=quality, method=6)
        if buffer.tell() <= 120_000:
            Path(sys.argv[2]).write_bytes(buffer.getvalue())
            break
    else:
        raise ValueError("Screenshot exceeds 120 KB")
`,
      png,
      join(output, id + ".webp"),
    ]);
  } finally {
    await style.evaluate((element) => element.parentNode?.removeChild(element));
    await page.evaluate(() =>
      document
        .querySelectorAll("[data-gd-highlight]")
        .forEach((element) => element.removeAttribute("data-gd-highlight")),
    );
    rmSync(png, { force: true });
  }
}
