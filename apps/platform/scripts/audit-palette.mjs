import { readFile, writeFile } from "node:fs/promises";
import { spawnSync } from "node:child_process";
const palette = JSON.parse(
  await readFile(new URL("../src/ui/palette.tokens.json", import.meta.url)),
);
let output =
  "SlimTeam P1 iteration 3 · A and B · identity order: " +
  palette.order.join(", ") +
  "\n";
let failed = false;
for (const direction of ["a", "b"])
  for (const mode of ["light", "dark"])
    for (const pairs of ["adjacent", "all"]) {
      const colors =
        pairs === "all"
          ? palette[mode].series.slice(0, 3)
          : palette[mode].series;
      const args = [
        "../../docs/platform/design-skills/dataviz/scripts/validate_palette.js",
        colors.join(","),
        "--mode",
        mode,
        "--surface",
        palette.surfaces[direction][mode],
        "--pairs",
        pairs,
      ];
      const result = spawnSync(process.execPath, args, { encoding: "utf8" });
      output += `\nDirection ${direction.toUpperCase()} · $ node ${args.join(" ")}\n${result.stdout}\nexit ${result.status}\n`;
      if (result.status !== 0) failed = true;
    }
await writeFile(
  new URL("../../../docs/platform/reports/P1-palette.txt", import.meta.url),
  output,
);
console.log(output);
if (failed) process.exitCode = 1;
