import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { result } from "../../shell/model";
import { InstructionLink } from "../../help/RichText";
import { Badge, Card } from "../../ui/primitives";
import { DateValue, State } from "../../ui/Operations";
import { adminKey } from "./p18-model";
import { systemHealthCopy as copy } from "./system-health-copy";
import "./platform-health.css";

const tones = { ok: "success", warning: "serious", critical: "danger", unknown: "neutral" } as const;

export function PlatformHealth() {
  const query = useQuery({
    queryKey: [...adminKey, "system-health"],
    queryFn: ({ signal }) => result(api.GET("/v3/settings/system-health", { signal })),
    refetchInterval: 60_000,
  });
  const checks = query.data?.checks;
  return (
    <Card className="p18-card platform-health" title={copy.title}>
      <State query={query} />
      {checks && (
        <>
          {checks[0]?.checked_at && (
            <p className="muted platform-health-checked">
              {copy.checked} <DateValue value={checks[0].checked_at} time zone="Europe/Moscow" />
            </p>
          )}
          <ul className="platform-health-list">
            {checks.map((check) => (
              <li key={check.code}>
                <div className="platform-health-heading">
                  <h3>{check.label}</h3>
                  <Badge tone={tones[check.status]}>{copy.status[check.status]}</Badge>
                </div>
                <p>{check.detail}</p>
                {check.since && (
                  <p className="muted">{copy.since} <DateValue value={check.since} time zone="Europe/Moscow" /></p>
                )}
                <InstructionLink className="platform-health-link" href={check.href}>{check.action}</InstructionLink>
              </li>
            ))}
          </ul>
        </>
      )}
    </Card>
  );
}
