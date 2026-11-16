import { canvasColor } from "./canvas-color";

const MODERN = /\b(?:oklch|oklab|lch|lab|color)\(/i;
const cache = new Map<string, string>();

/**
 * ECharts (zrender) parses only hex/rgb/hsl colours. Design tokens are OKLCH,
 * and on hover ECharts derives an emphasis colour from the fill; with an
 * unparseable OKLCH string that yields an invalid fill and the hovered bar
 * disappears. Convert every modern colour to sRGB before it reaches ECharts.
 */
export function echartsColor(value: string): string {
  if (!MODERN.test(value)) return value;
  const cached = cache.get(value);
  if (cached) return cached;
  const rgb = canvasColor(value);
  if (rgb !== value) cache.set(value, rgb);
  return rgb;
}

/** Deep-copies plain option objects/arrays, converting colour strings; functions and class instances are kept as is. */
export function echartsColors<T>(option: T): T {
  const walk = (value: unknown): unknown => {
    if (typeof value === "string") return echartsColor(value);
    if (Array.isArray(value)) return value.map(walk);
    if (value && typeof value === "object") {
      const proto = Object.getPrototypeOf(value);
      if (proto !== Object.prototype && proto !== null) return value;
      return Object.fromEntries(
        Object.entries(value as Record<string, unknown>).map(([k, v]) => [k, walk(v)]),
      );
    }
    return value;
  };
  return walk(option) as T;
}
