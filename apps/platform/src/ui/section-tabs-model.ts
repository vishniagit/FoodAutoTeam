/**
 * R25: which primary tabs go into «⋯ Ещё» so the row fits `available` px.
 * Tabs keep their order; the last ones move first; the active tab never moves.
 * A tab whose width is not known yet (never rendered) counts as 120 px.
 */
export function overflowTabs(
  order: string[],
  widths: Map<string, number>,
  active: string,
  available: number,
  gap: number,
  moreWidth: number,
): string[] {
  if (!(available > 0)) return [];
  const width = (value: string) => widths.get(value) ?? 120;
  const total = (values: string[]) =>
    values.reduce((sum, value) => sum + width(value), 0) + Math.max(0, values.length - 1) * gap;
  if (total(order) <= available) return [];
  const shown = [...order];
  const hidden: string[] = [];
  while (shown.length > 1 && total(shown) + gap + moreWidth > available) {
    const index = shown.map((value) => value !== active).lastIndexOf(true);
    if (index < 0) break;
    hidden.unshift(shown[index]);
    shown.splice(index, 1);
  }
  return hidden;
}
