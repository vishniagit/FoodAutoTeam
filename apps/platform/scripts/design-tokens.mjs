import { readFile, writeFile } from "node:fs/promises";
import { format } from "prettier";
const palettes = JSON.parse(
  await readFile(new URL("../src/ui/palette.tokens.json", import.meta.url)),
);
function oklch(hex) {
  const rgb = hex
    .match(/[a-f\d]{2}/gi)
    .map((x) => parseInt(x, 16) / 255)
    .map((x) => (x <= 0.04045 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4));
  const [r, g, b] = rgb;
  const l = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b),
    m = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b),
    s = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b);
  const L = 0.2104542553 * l + 0.793617785 * m - 0.0040720468 * s,
    a = 1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s,
    c = 0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s;
  return `oklch(${(L * 100).toFixed(3)}% ${Math.hypot(a, c).toFixed(5)} ${(((Math.atan2(c, a) * 180) / Math.PI + 360) % 360).toFixed(3)})`;
}
const lightNeutral = [
  "#fbfcfc",
  "#f6f7f8",
  "#edeef0",
  "#e3e5e7",
  "#d2d4d8",
  "#bec1c6",
  "#a1a5aa",
  "#82878d",
  "#595e64",
  "#4b5056",
  "#41454b",
  "#27292c",
];
const darkNeutral = [
  "#0f0f10",
  "#171718",
  "#212223",
  "#2a2b2d",
  "#36383b",
  "#45484c",
  "#5a5e63",
  "#797e84",
  "#b5bbc2",
  "#c5cbd2",
  "#d6dbe2",
  "#eceff3",
];
const lightAccent = [
  "#fbfcfc",
  "#f6f7f8",
  "#edeef0",
  "#e3e5e7",
  "#d2d4d8",
  "#bec1c6",
  "#a1a5aa",
  "#82878d",
  "#595e64",
  "#4b5056",
  "#41454b",
  "#27292c",
];
const darkAccent = [
  "#0f0f10",
  "#171718",
  "#212223",
  "#2a2b2d",
  "#36383b",
  "#45484c",
  "#5a5e63",
  "#797e84",
  "#b5bbc2",
  "#c5cbd2",
  "#d6dbe2",
  "#eceff3",
];
const base = {
  bg: "#f5f8f6",
  surface: "#ffffff",
  "surface-hover": "#edf3ef",
  sidebar: "#f0f5f1",
  text: "#1d3025",
  muted: "#52675a",
  border: "#d7e2d9",
  "border-strong": "#829d8b",
  accent: "#187253",
  "accent-hover": "#135e45",
  "accent-soft": "#dff3e7",
  "on-accent": "#ffffff",
  success: "#246240",
  "success-soft": "#e5f1e8",
  warning: "#86510c",
  "warning-soft": "#fff1d6",
  serious: "#9b471e",
  "serious-soft": "#fff0e5",
  danger: "#ab3539",
  "danger-soft": "#fce9e8",
  info: "#365b8d",
  "info-soft": "#e8eff9",
  focus: "#137865",
  canvas: "#e4e9e2",
  art: "#e2e8d8",
  "art-ink": "#335044",
  "chart-grid": "#e4ece6",
};
const dark = {
  bg: "#151d19",
  surface: "#1d2821",
  "surface-hover": "#29372d",
  sidebar: "#101713",
  text: "#edf5ee",
  muted: "#b0c1b4",
  border: "#3b4f41",
  "border-strong": "#718b78",
  accent: "#9ee3bb",
  "accent-hover": "#c1f0d1",
  "accent-soft": "#193825",
  "on-accent": "#142a1d",
  success: "#a4dbb7",
  "success-soft": "#293f32",
  warning: "#f2ca84",
  "warning-soft": "#41351f",
  serious: "#f4ba99",
  "serious-soft": "#443025",
  danger: "#f4b1b3",
  "danger-soft": "#432a2d",
  info: "#afccf4",
  "info-soft": "#25374c",
  focus: "#b6e7c9",
  canvas: "#101712",
  art: "#334433",
  "art-ink": "#c2d6bf",
  "chart-grid": "#304235",
};
function modeTokens(mode) {
  const colors = {
    ...(mode === "light" ? base : dark),
    ...(mode === "light"
      ? {
          label: "#20242c",
          "label-secondary": "#5d6470",
          "label-tertiary": "#6b7079",
          background: "#ffffff",
          "background-grouped": "#f4f5f7",
          "surface-elevated": "#ffffff",
          fill: "rgb(120 120 128 / .20)",
          "fill-secondary": "rgb(120 120 128 / .16)",
          "fill-tertiary": "rgb(120 120 128 / .10)",
          separator: "rgb(60 60 67 / .22)",
          accent: "#344054",
          "accent-hover": "#20242c",
          "accent-soft": "#eceef2",
          focus: "#344054",
          "switch-thumb-fill": "#ffffff",
        }
      : {
          label: "#eef0f5",
          "label-secondary": "#aeb5c2",
          "label-tertiary": "#9aA2b1",
          background: "#1c1f26",
          "background-grouped": "#14161b",
          "surface-elevated": "#282d37",
          fill: "rgb(120 120 128 / .40)",
          "fill-secondary": "rgb(120 120 128 / .32)",
          "fill-tertiary": "rgb(120 120 128 / .24)",
          separator: "rgb(170 177 191 / .26)",
          accent: "#d3deeb",
          "accent-hover": "#eef0f5",
          "accent-soft": "#282d37",
          focus: "#d3deeb",
          "switch-thumb-fill": "#ffffff",
          "on-accent": "#14161b",
        }),
    bg: "var(--background-grouped)",
    surface: "var(--background)",
    sidebar: "var(--background-grouped)",
    text: "var(--label)",
    muted: "var(--label-secondary)",
    border: "var(--separator)",
    "surface-hover": "var(--fill-tertiary)",
  };
  (mode === "light" ? lightNeutral : darkNeutral).forEach(
    (v, i) => (colors[`neutral-${i + 1}`] = v),
  );
  (mode === "light" ? lightAccent : darkAccent).forEach(
    (v, i) => (colors[`accent-${i + 1}`] = v),
  );
  palettes[mode].series.forEach((v, i) => (colors[`series-${i + 1}`] = v));
  ["wb", "ozon", "ym"].forEach((key, i) => {
    colors[`mp-${key}`] = palettes[mode].series[i];
    colors[`series-${i + 1}`] = `var(--mp-${key})`;
    colors[`mp-${key}-soft`] =
      `color-mix(in srgb, var(--mp-${key}) ${mode === "light" ? 10 : 20}%, var(--surface))`;
    colors[`mp-${key}-ink`] = "var(--text)";
    colors[key] = `var(--mp-${key})`;
    colors[`${key}-soft`] = `var(--mp-${key}-soft)`;
  });
  return colors;
}
function declarations(tokens, convert) {
  return Object.entries(tokens)
    .map(
      ([key, value]) =>
        `  --${key}: ${convert && value.startsWith("#") ? oklch(value) : value};`,
    )
    .join("\n");
}
const shared = `
  --font: -apple-system, BlinkMacSystemFont, 'SF Pro Text', 'SF Pro Display', 'Inter Variable', 'Segoe UI', Roboto, sans-serif;
  ${typography(false)}
  --type-kpi-fluid-size: clamp(var(--type-subhead-size), 10.5cqi, var(--type-large-title-size));
  --type-hidden-size: 0px;
  --text-xs:var(--type-footnote-size); --text-caption:var(--type-subhead-size); --text-sm:var(--type-body-size); --text-md:var(--type-title3-size); --text-lg:var(--type-title2-size); --text-xl:var(--type-large-title-size);
  --s1:4px; --s2:8px; --s3:12px; --s4:16px; --s5:24px; --s6:32px; --s7:48px; --s20:20px; --s40:40px; --s64:64px;
  --radius-control:10px; --radius-compact:8px; --radius-card:16px; --radius-panel:20px; --radius-group:12px; --radius-menu:12px; --radius-pill:999px; --radius-checkbox:4px;
  --r1:var(--radius-control); --r2:var(--radius-card); --r3:var(--radius-panel); --r-pill:var(--radius-pill);
  --fast:120ms; --normal:180ms; --panel:240ms; --screen:320ms; --ease:cubic-bezier(.2,0,0,1);
  --control:32px; --control-compact:28px; --row:32px; --menu-row:32px; --panel-width:384px; --separator-width:1px;
  --switch-width:38px; --switch-height:22px; --switch-thumb:18px; --switch-travel:16px;
  --press-ease:linear(0, .52 12%, .89 28%, 1.04 45%, 1.01 70%, 1);
  --accent-on:var(--on-accent); --chart-selection:var(--accent);
  --focus-ring:color-mix(in srgb,var(--focus) 40%,transparent);
  --material-background:color-mix(in srgb,var(--surface-elevated) 88%,transparent);
  --material-filter:saturate(180%) blur(20px);
  --shadow:0 2px 6px rgb(20 24 32 / .08),0 8px 24px rgb(20 24 32 / .08);
  --shadow-segment:0 1px 3px rgb(20 24 32 / .14);
  --shadow-card:none;
  --shadow-raised:var(--shadow);
  --shadow-overlay:0 8px 24px rgb(20 24 32 / .10),0 24px 64px rgb(20 24 32 / .14);
  --scrim:rgb(12 16 24 / .28);
`;
function typography(phone) {
  const styles = [
    ["caption", 11, 12, 400],
    ["footnote", 12, 13, 400],
    ["subhead", 13, 15, 400],
    ["body", 14, 17, 400],
    ["headline", 14, 17, 600],
    ["title3", 17, 20, 600],
    ["title2", 20, 22, 600],
    ["title1", 24, 28, 700],
    ["large-title", 28, 34, 700],
  ];
  return styles
    .map(([name, desktop, mobile, weight]) => {
      const size = phone ? mobile : desktop;
      return `--type-${name}-size:${size}px; --type-${name}-line:1.4; --type-${name}-weight:${weight}; --type-${name}-tracking:${size >= 24 ? "-.02em" : size >= 17 ? "-.01em" : "0"};`;
    })
    .join("\n");
}
const css = `/* Generated by scripts/design-tokens.mjs. sRGB fallbacks precede OKLCH roles. */
@import 'tailwindcss';
@font-face{font-family:'Inter Variable';src:url('/fonts/InterVariable-v2.woff2') format('woff2');font-style:normal;font-weight:100 900;font-display:swap;}
:root{color-scheme:light;\n${declarations(modeTokens("light"), false)}\n${shared}}
:root[data-theme='dark']{color-scheme:dark;\n${declarations(modeTokens("dark"), false)}\n--shadow:0 4px 16px rgb(0 0 0 / .32);--shadow-segment:0 1px 4px rgb(0 0 0 / .36);--shadow-overlay:0 12px 48px rgb(0 0 0 / .40);--scrim:rgb(5 7 12 / .64);}
@supports(color:oklch(50% .1 150)){
:root{\n${declarations(modeTokens("light"), true)}\n}
:root[data-theme='dark']{\n${declarations(modeTokens("dark"), true)}\n}}
@media(min-resolution:2dppx){:root{--separator-width:.5px;}}
@media(max-width:767px),(max-height:500px) and (pointer:coarse){:root{${typography(true)}--control:44px;--control-compact:44px;--row:44px;--menu-row:44px;--switch-width:51px;--switch-height:31px;--switch-thumb:27px;--switch-travel:20px;}}
@theme inline{--color-accent:var(--accent);--color-surface:var(--surface);--color-muted:var(--muted);--font-sans:var(--font);}
@media(prefers-reduced-motion:reduce){:root{--fast:0ms;--normal:0ms;--panel:0ms;--screen:0ms;}*,*::before,*::after{animation-duration:.01ms!important;transition-duration:.01ms!important;scroll-behavior:auto!important;}::view-transition-group(*){animation:none!important;}}
`;
await writeFile(
  new URL("../src/ui/tokens.css", import.meta.url),
  await format(css, { parser: "css" }),
);

// Both directions share component code and semantic roles; only values change.
const directions = {
  b: {
    light: {
      bg: "#f4f5f7",
      surface: "#ffffff",
      sidebar: "#fafbfc",
      text: "#20242c",
      muted: "#5d6470",
      border: "#dce0e6",
      "surface-hover": "#eceef2",
      "border-strong": "#929aa7",
      canvas: "#e7eaf0",
      "chart-grid": "#e5e8ee",
    },
    dark: {
      bg: "#14161b",
      surface: "#1c1f26",
      sidebar: "#181a20",
      text: "#eef0f5",
      muted: "#aeb5c2",
      border: "#363c48",
      "surface-hover": "#282d37",
      "border-strong": "#747e90",
      canvas: "#111318",
      "chart-grid": "#303641",
    },
  },
};
let directionCSS = "/* Generated neutral B surfaces. */\n";
for (const [direction, modes] of Object.entries(directions))
  for (const [mode, roles] of Object.entries(modes)) {
    const selector = `:root[data-direction="${direction}"]${mode === "dark" ? '[data-theme="dark"]' : ':not([data-theme="dark"])'}`;
    directionCSS += `${selector}{${Object.entries(roles)
      .filter(
        ([key]) =>
          !["accent", "accent-hover", "accent-soft", "on-accent"].includes(key),
      )
      .map(([k, v]) => `--${semanticRole(k)}:${v};`)
      .join("")}}\n`;
    directionCSS += `@supports (color:oklch(50% .1 150)){${selector}{${Object.entries(
      roles,
    )
      .filter(
        ([key]) =>
          !["accent", "accent-hover", "accent-soft", "on-accent"].includes(key),
      )
      .map(([k, v]) => `--${semanticRole(k)}:${oklch(v)};`)
      .join("")}}}\n`;
  }
directionCSS += `:root{--kpi-number:var(--type-large-title-size);--hero-fill:var(--surface);--kpi-fill:var(--surface);--section-fill:var(--surface);--chart-height:280px;--chart-fill-opacity:.1;--direction-heading:var(--type-large-title-size);}\n`;
directionCSS += `:root[data-direction="b"]{--kpi-number:var(--type-large-title-size);--direction-heading:var(--type-large-title-size);--hero-fill:var(--surface);--kpi-fill:var(--surface);--section-fill:var(--surface);--chart-height:320px;--chart-fill-opacity:.14;}\n`;
await writeFile(
  new URL("../src/ui/directions.tokens.css", import.meta.url),
  await format(directionCSS, { parser: "css" }),
);

await import("./personalization-tokens.mjs");

function semanticRole(key) {
  return (
    {
      bg: "background-grouped",
      surface: "background",
      sidebar: "background-sidebar",
      text: "label",
      muted: "label-secondary",
      border: "separator",
      "surface-hover": "surface-hover",
    }[key] || key
  );
}
