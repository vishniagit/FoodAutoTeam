import { ScreenAddress } from "./address";
import { createContext, useContext, type ReactNode } from "react";
import type { Me, Prefs, SearchItem } from "../shell/model";
import { usePrefs } from "../shell/preferences";
import { MotionPolicy } from "./Motion";
import "./experience.css";
type Experience = {
  dismiss: () => void;
  me: Me;
  update: (patch: Partial<Prefs>) => void;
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
  return (
    <ScreenAddress.Provider value={address}>
      <Context.Provider value={{ me, dismiss, update, go, inspect, open }}>
        <MotionPolicy reduced={me.prefs.reduced_motion ?? false}>
          {children}
        </MotionPolicy>
      </Context.Provider>
    </ScreenAddress.Provider>
  );
}
