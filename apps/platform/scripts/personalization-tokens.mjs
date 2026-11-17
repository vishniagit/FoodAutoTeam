import { writeFile } from "node:fs/promises";
import { format } from "prettier";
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
// V6's quiet accent-11 links and neutral direction B belong in the generator.
css += `:root[data-accent]{--accent:var(--accent-11);--accent-hover:var(--accent-10);--accent-soft:var(--accent-3);--on-accent:var(--accent-on);--focus:var(--accent-focus);--chart-selection:var(--accent-selection);--personalize:200ms;}\n`;
for (const [name, entry] of Object.entries(audit.light))
  css += `.swatch-${name}{--swatch:${entry.primary};}\n`;
const scales = {
  compact: {
    text: "var(--type-body-size)",
    caption: "var(--type-footnote-size)",
    title: "var(--type-title2-size)",
    kpi: "var(--type-title1-size)",
    control: "var(--control)",
    row: "32px",
    icon: "16px",
    card: "12px",
    gap: "8px",
    page: "12px",
    sidebar: "200px",
    chart: "160px",
    columns: "6",
    sixcols: "6",
    topbar: "40px",
    heading: "var(--type-headline-size)",
    hero: "var(--type-large-title-size)",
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
    text: "var(--type-body-size)",
    caption: "var(--type-footnote-size)",
    title: "var(--type-title2-size)",
    kpi: "var(--type-large-title-size)",
    control: "var(--control)",
    row: "32px",
    icon: "16px",
    card: "20px",
    gap: "16px",
    page: "24px",
    sidebar: "240px",
    chart: "240px",
    columns: "4",
    sixcols: "3",
    topbar: "56px",
    heading: "var(--type-headline-size)",
    hero: "var(--type-large-title-size)",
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
    text: "var(--type-body-size)",
    caption: "var(--type-footnote-size)",
    title: "var(--type-title2-size)",
    kpi: "var(--type-large-title-size)",
    control: "var(--control)",
    row: "44px",
    icon: "20px",
    card: "32px",
    gap: "28px",
    page: "40px",
    sidebar: "280px",
    chart: "320px",
    columns: "3",
    sixcols: "3",
    topbar: "64px",
    heading: "var(--type-headline-size)",
    hero: "var(--type-large-title-size)",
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
    )}--row:var(--density-row);--kpi-number:var(--density-kpi);--chart-height:var(--density-chart);--direction-heading:var(--density-hero);}\n`;
css += `:root{--card-shadow:none;--hero-text:var(--text);--hero-muted:var(--muted);--hero-action-fill:var(--surface);--hero-action-text:var(--text);--hero-action-border:var(--border);--kpi-scale:1;--market-mix:8%;--spark-fill:transparent;--spark-fill-opacity:0;--chart-fill-opacity:.08;}
:root[data-direction="b"]{--hero-fill:var(--surface);--hero-text:var(--text);--hero-muted:var(--muted);--hero-action-fill:var(--surface);--hero-action-text:var(--text);--hero-action-border:var(--border);--kpi-fill:var(--surface);--section-fill:var(--surface);--card-shadow:none;--kpi-scale:1;}
@media(prefers-reduced-motion:reduce){:root[data-accent]{--personalize:0ms;}}
`;
await writeFile(
  new URL("../src/ui/personalization.tokens.css", import.meta.url),
  await format(css, { parser: "css" }),
);
await writeFile(
  new URL("../src/ui/accents.tokens.json", import.meta.url),
  JSON.stringify(audit, null, 2) + "\n",
);
