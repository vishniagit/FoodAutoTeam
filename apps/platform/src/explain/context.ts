import { createContext, useContext } from "react";
import type { ExplainRequest } from "./model";

export const ExplainContext = createContext<((request: ExplainRequest) => void) | null>(null);
export const useExplain = () => useContext(ExplainContext);
