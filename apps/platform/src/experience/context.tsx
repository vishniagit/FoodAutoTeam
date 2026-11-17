import { ScreenAddress } from "./address";
import { createContext, useContext, useMemo, type ReactNode } from "react";
import type { Me, SearchItem } from "../shell/model";
import { usePrefs, type PrefsPatch } from "../shell/preferences";
import { MotionPolicy } from "./Motion";
import "./experience.css";
type Experience = {
  dismiss: () => void;
  me: Me;
  update: (patch: PrefsPatch) => void;
  go: (path: string) => void;
  inspect: (item: SearchItem) => void;
  open: (item: SearchItem, path?: string) => void;
};
const Context = createContext<Experience | null>(null);
export function useExperience() {
  return useContext(Context);
}
export function ExperienceProvider({
  me,
  address,
  dismiss,
  go,
  inspect,
  open,
  children,
}: Omit<Experience, "update"> & { address: string; children: ReactNode }) {
  const { update } = usePrefs(me);
  // Address changes must not rerender every cell/link of kept-alive screens.
  const value = useMemo(
    () => ({ me, dismiss, update, go, inspect, open }),
    [me, dismiss, update, go, inspect, open],
  );
  return (
    <ScreenAddress.Provider value={address}>
      <Context.Provider value={value}>
        <MotionPolicy reduced={me.prefs.reduced_motion ?? false}>
          {children}
        </MotionPolicy>
      </Context.Provider>
    </ScreenAddress.Provider>
  );
}
