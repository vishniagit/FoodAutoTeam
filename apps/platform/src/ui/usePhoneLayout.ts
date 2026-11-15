import { useSyncExternalStore } from "react";

export const phoneQuery =
  "(max-width: 767px), (max-height: 500px) and (pointer: coarse)";
const subscribe = (notify: () => void) => {
  if (typeof window.matchMedia !== "function") return () => {};
  const media = window.matchMedia(phoneQuery);
  media.addEventListener("change", notify);
  return () => media.removeEventListener("change", notify);
};
export function usePhoneLayout() {
  return useSyncExternalStore(
    subscribe,
    () =>
      typeof window.matchMedia === "function" &&
      window.matchMedia(phoneQuery).matches,
    () => false,
  );
}
