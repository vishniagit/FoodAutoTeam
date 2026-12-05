import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import { result } from "../api/result";
import { aiDisabled, aiSettings } from "../i18n/terms";

export const aiAvailabilityKey = ["platform", "ai", "availability"] as const;

export function useAIAvailability(
  taskCode: string,
  feature: string,
  enabled = true,
) {
  const query = useQuery({
    queryKey: [...aiAvailabilityKey, taskCode],
    queryFn: ({ signal }) =>
      result(
        api.GET("/v3/ai/availability", {
          signal,
          params: { query: { task_code: taskCode } },
        }),
      ),
    enabled,
    staleTime: 15_000,
    refetchInterval: 30_000,
    retry: false,
  });
  const available = enabled && !query.isError && query.data?.available === true;
  const reason = query.data?.reason_code;
  const settings =
    query.isError || (reason !== "global_off" && reason !== "task_off")
      ? undefined
      : aiDisabled(feature, reason === "global_off");
  const message = query.isError
    ? aiSettings.unavailable
    : (settings?.title ??
      query.data?.reason ??
      (available ? undefined : aiSettings.checking));
  return { available, message, settings, show: enabled && !available };
}

export function AIAvailabilityNotice({
  availability,
}: {
  availability: ReturnType<typeof useAIAvailability>;
}) {
  const { message, settings, show } = availability;
  if (!show) return null;
  return (
    <span role="status" className="muted small">
      {message}
      {settings && (
        <>
          {" "}
          {settings.action} <a href={settings.href}>{settings.link}</a>
        </>
      )}
    </span>
  );
}
