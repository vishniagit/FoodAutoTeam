import { createContext, useContext } from "react";
import type { PinnedBlock } from "./blocks";
export const LayoutPage = createContext<string | null>(null);
export const BlockProjection = createContext<PinnedBlock | null>(null);
export const BlockEmbedded = createContext(false);
export const ProjectionTitle = createContext<((title: string) => void) | null>(
  null,
);
export const useBlockProjection = () => useContext(BlockProjection);
