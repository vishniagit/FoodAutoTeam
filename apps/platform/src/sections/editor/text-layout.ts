/** Keep whole words and shrink until every line fits the layer's safe rectangle. */
export function fitText(
  text: string,
  width: number,
  height: number,
  requested: number,
  measure: (text: string, size: number) => number,
) {
  let size = Math.max(1, requested),
    rows: string[] = [];
  for (; size >= 1; size -= 1) {
    rows = [];
    let tooWide = false;
    for (const paragraph of text.split("\n")) {
      let line = "";
      for (const word of paragraph.split(/\s+/).filter(Boolean)) {
        if (measure(word, size) > width) tooWide = true;
        const candidate = line ? `${line} ${word}` : word;
        if (line && measure(candidate, size) > width) {
          rows.push(line);
          line = word;
        } else line = candidate;
      }
      rows.push(line);
    }
    if (!tooWide && rows.length * size * 1.18 <= height) break;
  }
  return { text: rows.join("\n"), size: Math.max(1, size) };
}
