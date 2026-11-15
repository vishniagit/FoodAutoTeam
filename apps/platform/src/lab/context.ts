import { createContext, useContext } from "react";
import type { ScreenId, Product, Task } from "./content";
import type { Preferences } from "../lib/preferences";
export type LabContext = {
  role: string;
  theme: string;
  accent: Preferences["accent"];
  density: Preferences["density"];
  direction: Preferences["direction"];
  chartPatterns: boolean;
  preference: (patch: Partial<Preferences>) => void;
  productId: string;
  navigate: (screen: ScreenId) => void;
  openProduct: (product: Product) => void;
  inspect: (item: Product | Task) => void;
};
export const Context = createContext<LabContext | null>(null);
export function useLab() {
  const value = useContext(Context);
  if (!value) throw new Error("Lab context is required");
  return value;
}
