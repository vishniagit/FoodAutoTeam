import { useMemo, type ComponentProps } from "react";
import { useQuery } from "@tanstack/react-query";
import Chart from "./Chart";
import { Context, type LabContext } from "../lab/context";
import { getMe, sessionKey } from "../shell/model";

/** Adapt the P1 chart's preferences context; all plotted data comes from API props. */
export default function LiveChart(props: ComponentProps<typeof Chart>) {
  const { data: me } = useQuery({
    queryKey: sessionKey,
    queryFn: getMe,
    staleTime: 60_000,
  });
  const context = useMemo<LabContext>(
    () => ({
      role: me?.roles[0] ?? "head",
      theme: me?.prefs.theme ?? "light",
      accent: me?.prefs.accent ?? "green",
      density: me?.prefs.density ?? "comfort",
      direction: me?.prefs.direction ?? "a",
      chartPatterns: false,
      preference: () => {},
      productId: "",
      navigate: () => {},
      openProduct: () => {},
      inspect: () => {},
    }),
    [me],
  );
  return (
    <Context.Provider value={context}>
      <Chart {...props} guidance={props.guidance} />
    </Context.Provider>
  );
}
