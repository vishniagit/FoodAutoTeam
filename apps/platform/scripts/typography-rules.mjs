// Keep typography checks independent of the filesystem for regression fixtures.
export function typographyFailures(source) {
  const failures = [];
  const css = source.replace(/\/\*[\s\S]*?\*\//g, "");
  for (const match of css.matchAll(
    /(?:^|[;{])\s*(font-size|font)\s*:\s*([^;}]+)/g,
  )) {
    const value = match[2].replace(/\s*!important\s*$/, "").trim();
    if (value === "inherit") continue;
    if (match[1] === "font-size" && !/^var\(--type-[\w-]+-size\)$/.test(value))
      failures.push(`font-size must use a --type-*-size token: ${value}`);
    if (
      match[1] === "font" &&
      (!/var\(--type-[\w-]+-size\)/.test(value) ||
        /\b[\d.]+(?:px|pt|rem|em|vw)\b/.test(value))
    )
      failures.push(`font shorthand must use typography tokens: ${value}`);
  }
  return failures;
}
