import { createContext, useContext } from "react";
export const ScreenAddress = createContext<string | null>(null);
export const ScreenActive = createContext(true);
export function useScreenActive() {
  return useContext(ScreenActive);
}
export function useScreenAddress() {
  const frozen = useContext(ScreenAddress);
  return (
    frozen ??
    (typeof location === "undefined"
      ? "/"
      : location.pathname + location.search)
  );
}
