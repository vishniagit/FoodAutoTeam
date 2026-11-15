import { writeFile } from "node:fs/promises";
import {
  contrast,
  deltaE,
} from "../../../docs/platform/design-skills/dataviz/scripts/validate_palette.js";
import palette from "../src/ui/palette.tokens.json" with { type: "json" };
const families = {
  green: [155, 0.14],
  blue: [255, 0.2],
  indigo: [280, 0.2],
  violet: [305, 0.2],
  pink: [335, 0.2],
  orange: [48, 0.19],
  teal: [185, 0.12],
  graphite: [255, 0.012],
};
const levels = {
  light: [
    0.99, 0.975, 0.95, 0.92, 0.87, 0.81, 0.72, 0.62, 0.48, 0.43, 0.39, 0.28,
  ],
  dark: [
    0.17, 0.205, 0.25, 0.29, 0.34, 0.4, 0.48, 0.59, 0.79, 0.84, 0.89, 0.95,
  ],
};
const chromas = [
  0.08, 0.13, 0.22, 0.32, 0.45, 0.6, 0.75, 0.9, 1, 1, 0.88, 0.55,
];
function rgb(l, c, h) {
  const a = c * Math.cos((h * Math.PI) / 180),
    b = c * Math.sin((h * Math.PI) / 180);
  const x = (l + 0.3963377774 * a + 0.2158037573 * b) ** 3,
    y = (l - 0.1055613458 * a - 0.0638541728 * b) ** 3,
    z = (l - 0.0894841775 * a - 1.291485548 * b) ** 3;
  return [
    4.0767416621 * x - 3.3077115913 * y + 0.2309699292 * z,
    -1.2684380046 * x + 2.6097574011 * y - 0.3413193965 * z,
    -0.0041960863 * x - 0.7034186147 * y + 1.707614701 * z,
  ];
}
function color(l, c, h) {
  let channels = rgb(l, c, h);
  while (channels.some((v) => v < 0 || v > 1) && c > 0.001) {
    c *= 0.97;
    channels = rgb(l, c, h);
  }
  const hex =
    "#" +
    channels
      .map((v) =>
        Math.round(
          255 * (v <= 0.0031308 ? 12.92 * v : 1.055 * v ** (1 / 2.4) - 0.055),
        )
          .toString(16)
          .padStart(2, "0"),
      )
      .join("");
  return { hex, oklch: `oklch(${l * 100}% ${c.toFixed(5)} ${h})` };
}
let css =
  "/* Generated: personal accents, semantic aliases, three density scales. */\n";
const audit = {};
for (const [mode, ls] of Object.entries(levels)) {
  audit[mode] = {};
  for (const [name, [h, c]] of Object.entries(families)) {
    const familyLevels =
      mode === "light" && name === "orange"
        ? [
            0.99, 0.975, 0.95, 0.93, 0.89, 0.85, 0.81, 0.76, 0.7, 0.64, 0.48,
            0.28,
          ]
        : mode === "dark" && (name === "pink" || name === "orange")
          ? ls.map((l, i) => (i === 8 ? (name === "pink" ? 0.74 : 0.7) : l))
          : ls;
    const steps = familyLevels.map((l, i) => color(l, c * chromas[i], h));
    const primary = steps[8],
      on = contrast("#ffffff", primary.hex) >= 4.5 ? "#ffffff" : "#101522";
    const distances = Object.fromEntries(
      palette.order
        .slice(0, 3)
        .map((key, i) => [key, deltaE(primary.hex, palette[mode].series[i])]),
    );
    const neutral = mode === "light" ? "#344054" : "#d3deeb";
    const selection =
      Math.min(...Object.values(distances)) < 15 ? neutral : primary.hex;
    const hero = mode === "light" ? primary : color(0.43, c, h);
    const heroText =
      contrast("#ffffff", hero.hex) >= 4.5 ? "#ffffff" : "#101522";
    const roles = {
      ...Object.fromEntries(steps.map((s, i) => [`accent-${i + 1}`, s.hex])),
      "accent-on": on,
      "accent-focus": steps[10].hex,
      "accent-selection": selection,
      "accent-hero": hero.hex,
      "accent-hero-text": heroText,
    };
    const selector = `:root[data-accent="${name}"]${mode === "dark" ? '[data-theme="dark"]' : ':not([data-theme="dark"])'}`;
    css += `${selector}{${Object.entries(roles)
      .map(([k, v]) => `--${k}:${v};`)
      .join("")}}\n`;
    css += `@supports(color:oklch(50% .1 150)){${selector}{${steps.map((s, i) => `--accent-${i + 1}:${s.oklch};`).join("")}}}\n`;
    audit[mode][name] = {
      steps: steps.map((s) => s.hex),
      primary: primary.hex,
      on,
      hero: hero.hex,
      heroText,
      heroContrast: contrast(heroText, hero.hex),
      buttonContrast: contrast(on, primary.hex),
      distances,
      neutralSelection: selection === neutral,
      selection,
    };
    if (contrast(on, primary.hex) < 4.5 || contrast(heroText, hero.hex) < 4.5)
      throw Error(`Accent text contrast: ${mode} ${name}`);
  }
}
css += `:root[data-accent]{--accent:var(--accent-11);--accent-hover:var(--accent-10);--accent-soft:var(--accent-3);--on-accent:var(--accent-on);--focus:var(--accent-focus);--chart-selection:var(--accent-selection);--personalize:200ms;}\n`;
for (const [name, entry] of Object.entries(audit.light))
  css += `.swatch-${name}{--swatch:${entry.primary};}\n`;
const scales = {
  compact: {
    text: "12.5px",
    caption: "12.5px",
    title: "18px",
    kpi: "22px",
    control: "28px",
    row: "28px",
    icon: "14px",
    card: "12px",
    gap: "8px",
    page: "12px",
    sidebar: "200px",
    chart: "160px",
    columns: "6",
    sixcols: "6",
    topbar: "40px",
    heading: "16px",
    hero: "20px",
    thumbnail: "24px",
    tablepad: "4px",
    subtitle: "none",
    navspace: "nowrap",
    catalog: "none",
    sectiongap: "8px",
    spark: "28px",
    profile: "32px",
  },
  comfort: {
    text: "14px",
    caption: "12.5px",
    title: "22px",
    kpi: "30px",
    control: "36px",
    row: "40px",
    icon: "16px",
    card: "20px",
    gap: "16px",
    page: "24px",
    sidebar: "240px",
    chart: "240px",
    columns: "4",
    sixcols: "3",
    topbar: "56px",
    heading: "16px",
    hero: "28px",
    thumbnail: "32px",
    tablepad: "8px",
    subtitle: "block",
    navspace: "normal",
    catalog: "flex",
    sectiongap: "20px",
    spark: "36px",
    profile: "40px",
  },
  spacious: {
    text: "15.5px",
    caption: "13px",
    title: "28px",
    kpi: "40px",
    control: "44px",
    row: "56px",
    icon: "20px",
    card: "32px",
    gap: "28px",
    page: "40px",
    sidebar: "280px",
    chart: "320px",
    columns: "3",
    sixcols: "3",
    topbar: "64px",
    heading: "20px",
    hero: "36px",
    thumbnail: "40px",
    tablepad: "12px",
    subtitle: "block",
    navspace: "normal",
    catalog: "flex",
    sectiongap: "28px",
    spark: "44px",
    profile: "48px",
  },
};
for (const [name, roles] of Object.entries(scales))
  css += `:root[data-density="${name}"]{${Object.entries(roles)
    .map(([k, v]) => `--density-${k}:${v};`)
    .join(
      "",
    )}--text-xs:var(--density-caption);--text-caption:var(--density-caption);--text-sm:var(--density-text);--control:var(--density-control);--row:var(--density-row);--kpi-number:var(--density-kpi);--chart-height:var(--density-chart);--direction-heading:var(--density-hero);}\n`;
css += `:root{--card-shadow:none;--hero-text:var(--text);--hero-muted:var(--muted);--hero-action-fill:var(--surface);--hero-action-text:var(--text);--hero-action-border:var(--border);--kpi-scale:1;--market-mix:8%;--spark-fill:transparent;--spark-fill-opacity:0;--chart-fill-opacity:.08;}
:root[data-direction="b"]{--r2:18px;--r3:20px;--hero-fill:var(--accent-hero);--hero-text:var(--accent-hero-text);--hero-muted:var(--accent-hero-text);--hero-action-fill:transparent;--hero-action-text:var(--accent-hero-text);--hero-action-border:var(--accent-hero-text);--kpi-fill:var(--surface);--section-fill:var(--surface);--card-shadow:0 4px 16px color-mix(in srgb,var(--accent-9) 12%,transparent);--kpi-scale:1.12;--market-mix:20%;--spark-fill-opacity:.16;--spark-fill:color-mix(in srgb,var(--series-1) 18%,transparent);--chart-fill-opacity:.22;}
:root[data-direction="b"][data-theme="dark"]{--bg:#0b1327;--sidebar:#0d172e;--surface:#15233c;--surface-hover:#1b2e4b;--border:#344b68;--chart-grid:#2d4059;--text:#f0f5ff;--muted:#bdcde4;--card-shadow:0 4px 20px color-mix(in srgb,var(--accent-9) 10%,transparent);}
@media(prefers-reduced-motion:reduce){:root[data-accent]{--personalize:0ms;}}
`;
await writeFile(
  new URL("../src/ui/personalization.tokens.css", import.meta.url),
  css,
);
await writeFile(
  new URL("../src/ui/accents.tokens.json", import.meta.url),
  JSON.stringify(audit, null, 2) + "\n",
);
