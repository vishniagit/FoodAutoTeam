import {
  createContext,
  useContext,
  useEffect,
  useLayoutEffect,
  useState,
  type ReactNode,
} from "react";
import { MotionConfig, useReducedMotion } from "motion/react";
import { setChartMotionPolicy } from "./chart-motion";
const Policy = createContext(false);
export function useMotionDisabled() {
  const context = useContext(Policy);
  const system = useReducedMotion();
  return context || !!system;
}
export function MotionPolicy({
  reduced,
  children,
}: {
  reduced: boolean;
  children: ReactNode;
}) {
  const [system, setSystem] = useState(
    () => matchMedia("(prefers-reduced-motion: reduce)").matches,
  );
  useEffect(() => {
    const media = matchMedia("(prefers-reduced-motion: reduce)");
    const sync = () => setSystem(media.matches);
    media.addEventListener("change", sync);
    return () => media.removeEventListener("change", sync);
  }, []);
  const disabled = reduced || system;
  useLayoutEffect(() => {
    document.documentElement.dataset.reducedMotion = String(disabled);
    setChartMotionPolicy(disabled);
    return () => {
      delete document.documentElement.dataset.reducedMotion;
      setChartMotionPolicy(false);
    };
  }, [disabled]);
  return (
    <Policy.Provider value={disabled}>
      <MotionConfig
        reducedMotion={disabled ? "always" : "never"}
        transition={{ duration: disabled ? 0 : 0.16 }}
      >
        {children}
      </MotionConfig>
    </Policy.Provider>
  );
}
