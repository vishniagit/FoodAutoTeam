'use client';
import {createContext,useContext} from 'react';

export type Density='compact'|'comfortable';
// Presentation only; persistence stays in the existing workspace-view preference.
export const DensityContext=createContext<Density>('compact');
export function useDensity(){return useContext(DensityContext)}
