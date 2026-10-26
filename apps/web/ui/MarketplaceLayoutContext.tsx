'use client';
import {createContext,useContext} from 'react';

/** Shared marketplace pages own their platform and period controls once. */
export const MarketplaceLayoutContext=createContext(false);
export const useMarketplaceLayout=()=>useContext(MarketplaceLayoutContext);
