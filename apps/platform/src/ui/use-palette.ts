import { useCallback, useEffect, useState } from "react";
export function usePalette(tokens: readonly string[]) {
  const read = useCallback(() => {
    const style = getComputedStyle(document.documentElement);
    return Object.fromEntries(
      tokens.map((token) => [token, style.getPropertyValue(token).trim()]),
    );
  }, [tokens]);
  const [palette, setPalette] = useState(read);
  useEffect(() => {
    const observer = new MutationObserver(() => setPalette(read()));
    observer.observe(document.documentElement, {
      attributes: true,
      attributeFilter: [
        "data-theme",
        "data-direction",
        "data-accent",
        "data-density",
      ],
    });
    return () => observer.disconnect();
  }, [read]);
  return palette;
}
