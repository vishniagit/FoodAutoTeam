import { readFile, writeFile } from "node:fs/promises";
import {
  contrast,
  deltaE,
} from "../../../docs/platform/design-skills/dataviz/scripts/validate_palette.js";
const accents = JSON.parse(
  await readFile("src/ui/accents.tokens.json", "utf8"),
);
const palette = JSON.parse(
  await readFile("src/ui/palette.tokens.json", "utf8"),
);
const rows = [];
const tokens = await readFile("src/ui/tokens.css", "utf8");
for (const [theme, colors] of Object.entries(accents))
  for (const [accent, p] of Object.entries(colors)) {
    if (p.steps.length !== 12 || new Set(p.steps).size !== 12)
      throw Error("Incomplete accent scale");
    const statusCSS =
      theme === "dark"
        ? tokens.slice(tokens.search(/:root\[data-theme=['"]dark['"]\]/))
        : tokens;
    const statusColor = (name) =>
      statusCSS.match(new RegExp(`--${name}:\\s*(#[a-f0-9]+)`))[1];
    const statusDeltaE = Object.fromEntries(
      ["success", "warning", "serious", "danger"].map((name) => [
        name,
        deltaE(p.primary, statusColor(name)),
      ]),
    );
    const statusTextContrast = Object.fromEntries(
      ["success", "warning", "serious", "danger"].map((name) => [
        name,
        contrast(statusColor(name), statusColor(`${name}-soft`)),
      ]),
    );
    if (
      ["pink", "orange"].includes(accent) &&
      Math.min(statusDeltaE.warning, statusDeltaE.danger) < 15
    )
      throw Error("Accent/status fill collision");
    if (Object.values(statusTextContrast).some((value) => value < 4.5))
      throw Error("Status text contrast");
    const distances = Object.fromEntries(
      palette.order
        .slice(0, 3)
        .map((key, i) => [key, deltaE(p.primary, palette[theme].series[i])]),
    );
    const neutral = Math.min(...Object.values(distances)) < 15;
    if (neutral !== p.neutralSelection || contrast(p.on, p.primary) < 4.5)
      throw Error("Invalid personal accent");
    rows.push({
      theme,
      accent,
      buttonContrast: contrast(p.on, p.primary),
      platformDeltaE: distances,
      selection: p.selection,
      neutralSelection: neutral,
      statusDeltaE,
      statusTextContrast,
    });
  }
const text =
  "P1 iteration 3 · Existing dataviz validator: contrast() and deltaE() (OKLab ×100). Accent is NOT a categorical series.\n" +
  rows
    .map(
      (r) =>
        `${r.theme} ${r.accent}: button ${r.buttonContrast.toFixed(2)}:1; ΔE WB ${r.platformDeltaE.wb.toFixed(2)}, Ozon ${r.platformDeltaE.ozon.toFixed(2)}, ЯМ ${r.platformDeltaE.ym.toFixed(2)}; selection ${r.neutralSelection ? "NEUTRAL" : "accent"} ${r.selection}; ΔE warning ${r.statusDeltaE.warning.toFixed(2)}, critical ${r.statusDeltaE.danger.toFixed(2)}; status text min ${Math.min(...Object.values(r.statusTextContrast)).toFixed(2)}:1; PASS`,
    )
    .join("\n") +
  "\n";
await writeFile("../../docs/platform/reports/P1-iteration3-accents.txt", text);
await writeFile(
  "../../docs/platform/reports/P1-iteration3-accents.json",
  JSON.stringify(rows, null, 2) + "\n",
);
console.log(text);
