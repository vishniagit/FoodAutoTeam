import { useState, type ReactNode } from "react";
import { ScreenAddress, ScreenActive } from "./address";
/** Keep three recent screens mounted so cached navigation does not rebuild canvases.
 * A session or permission change discards the entire cache. Hidden screens are inert. */
export function ScreenCache({
  screen: address,
  identity,
  children,
}: {
  screen: string;
  identity: string;
  children: ReactNode;
}) {
  // A task sheet belongs to the list: changing its identity must retain the
  // list's scroll, selection and filters while still updating its address.
  const url = new URL(address, "https://platform.invalid");
  if (url.pathname === "/tasks") url.searchParams.delete("task");
  const screen = url.pathname + url.search + url.hash;
  const [cache, setCache] = useState({
    identity,
    screen,
    items: [{ screen, content: children }],
  });
  if (cache.identity !== identity) {
    setCache({ identity, screen, items: [{ screen, content: children }] });
  } else if (cache.screen !== screen) {
    setCache({
      identity,
      screen,
      items: [
        ...cache.items.filter((item) => item.screen !== screen),
        { screen, content: children },
      ].slice(-3),
    });
  }
  return (
    <div className="p23-screen-cache">
      {cache.items.map((item) => (
        <ScreenAddress.Provider
          key={`${identity}:${item.screen}`}
          value={item.screen === screen ? address : item.screen}
        >
          <ScreenActive.Provider value={item.screen === screen}>
            <div
              className="p23-route"
              hidden={item.screen !== screen}
              aria-hidden={item.screen !== screen}
              inert={item.screen !== screen}
            >
              {item.screen === screen ? children : item.content}
            </div>
          </ScreenActive.Provider>
        </ScreenAddress.Provider>
      ))}
    </div>
  );
}
