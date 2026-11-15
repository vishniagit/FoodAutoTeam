export const safeAccents = new Set(["green", "teal", "graphite"]);
export const displayAccent = (accent: string) =>
  safeAccents.has(accent) ? accent : "green";
