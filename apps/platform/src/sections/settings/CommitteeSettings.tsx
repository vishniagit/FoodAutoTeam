import { useQuery } from "@tanstack/react-query";
import { Trash2 } from "lucide-react";
import { useState } from "react";
import { api } from "../../api/client";
import { ScreenLayout, ScreenBlock } from "../../experience/ScreenLayout";
import { ak12 as t } from "../../i18n/ak12";
import {
  Button,
  Card,
  Checkbox,
  IconButton,
  Input,
  PageHeader,
  Select,
  Switch,
} from "../../ui/primitives";
import { result } from "../new-products/request";
import {
  committeeKey,
  criteria,
  ticket,
  validPolicy,
  type Policy,
  type Schema,
} from "../new-products/committee/model";
import {
  Load,
  MutatingForm,
  SaveStatus,
  useCommitteeMutation,
} from "../new-products/committee/shared";
import "../new-products/committee/committee.css";

const emptySeat = (): Schema["Seat"] => ({
  employee_id: "",
  voting: true,
  chair: false,
  deputy_id: null,
});

export default function CommitteeSettings() {
  const query = useQuery({
    queryKey: [...committeeKey, "settings"],
    queryFn: () => result(api.GET("/v3/settings/assortment-committee")),
  });
  return (
    <div className="stack dashboard-gap">
      {!query.data && <PageHeader level={2} title={t.title} subtitle="" />}
      <Load
        pending={query.isPending}
        error={query.error}
        retry={query.refetch}
      />
      {query.data && (
        <PolicyEditor key={query.data.version} settings={query.data} />
      )}
    </div>
  );
}

function PolicyEditor({ settings }: { settings: Schema["SettingsView"] }) {
  const [policy, setPolicy] = useState<Policy>(settings.policy);
  const patch = (change: Partial<Policy>) =>
    setPolicy((current) => ({ ...current, ...change }));
  const mutation = useCommitteeMutation((updated: Policy) =>
    result(
      api.PUT("/v3/settings/assortment-committee", {
        body: { ...ticket(settings.version), policy: updated },
      }),
    ),
  );
  const members = policy.members ?? [];
  const staffOptions = settings.employees.map((person) => ({
    value: person.id,
    label: person.name,
  }));
  const voteSeats = members.filter((member) => member.voting).length;
  const voting = members.length ? voteSeats : settings.default_voting_seats;
  const weights = criteria.reduce(
    (sum, criterion) => sum + (policy.weights?.[criterion] ?? 0),
    0,
  );
  const updateSeat = (index: number, value: Partial<Schema["Seat"]>) =>
    patch({
      members: members.map((member, position) =>
        position === index
          ? { ...member, ...value }
          : value.chair
            ? { ...member, chair: false }
            : member,
      ),
    });
  const removeSeat = (index: number) =>
    patch({
      members: members.filter((_, position) => position !== index),
      secretary_id:
        policy.secretary_id === members[index].employee_id
          ? null
          : policy.secretary_id,
    });
  const numeric = (
    label: string,
    value: number,
    min: number,
    max: number,
    onChange: (number: number) => void,
  ) => (
    <Input
      key={label}
      label={label}
      type="number"
      min={min}
      max={max}
      value={value}
      onChange={(event) => onChange(Number(event.target.value))}
    />
  );

  const canSave =
    validPolicy(policy) && !members.some((seat) => !seat.employee_id);
  return (
    <>
      <PageHeader
        level={2}
        title={t.title}
        subtitle={settings.recommended ? t.defaultSettings : ""}
        action={
          <Button
            variant="primary"
            disabled={mutation.isPending || !canSave}
            onClick={() => mutation.mutate(policy)}
          >
            {t.save}
          </Button>
        }
      />
      <ScreenLayout page="settings:assortment-committee">
        <ScreenBlock id="committee-roster" title={t.chairs} defaultWidth="full">
          <Card title={t.chairs}>
            <div className="ak12-stack">
              {!members.length && <p className="muted">{t.noPolicy}</p>}
              {members.map((member, index) => (
                <div
                  key={index}
                  className="ak12-seat"
                  role="group"
                  aria-label={`${t.member} ${index + 1}`}
                >
                  <Select
                    label={t.member}
                    value={member.employee_id || "none"}
                    options={[
                      { value: "none", label: t.choose },
                      ...staffOptions,
                    ]}
                    onChange={(employee) => {
                      if (policy.secretary_id === member.employee_id)
                        patch({ secretary_id: null });
                      updateSeat(index, {
                        employee_id: employee === "none" ? "" : employee,
                      });
                    }}
                  />
                  <Select
                    label={t.memberRole}
                    value={member.voting ? "voting" : "discussion"}
                    options={[
                      { value: "voting", label: t.voting },
                      { value: "discussion", label: t.discussion },
                    ]}
                    onChange={(value) =>
                      updateSeat(index, {
                        voting: value === "voting",
                        chair: value === "voting" && member.chair,
                      })
                    }
                  />
                  <Select
                    label={t.deputy}
                    value={member.deputy_id ?? "none"}
                    options={[
                      { value: "none", label: t.noDeputy },
                      ...staffOptions.filter(
                        (person) => person.value !== member.employee_id,
                      ),
                    ]}
                    onChange={(deputy) =>
                      updateSeat(index, {
                        deputy_id: deputy === "none" ? null : deputy,
                      })
                    }
                  />
                  <Checkbox
                    label={t.chair}
                    checked={member.chair}
                    showLabel
                    onChange={(chair) =>
                      updateSeat(index, {
                        chair,
                        voting: member.voting || chair,
                      })
                    }
                  />
                  <IconButton
                    label={`${t.remove}: ${t.member} ${index + 1}`}
                    onClick={() => removeSeat(index)}
                  >
                    <Trash2 size={16} aria-hidden />
                  </IconButton>
                </div>
              ))}
              <div>
                <Button
                  disabled={members.length >= settings.employees.length}
                  onClick={() => patch({ members: [...members, emptySeat()] })}
                >
                  {t.add}
                </Button>
              </div>
              <Select
                label={t.secretary}
                value={policy.secretary_id || "none"}
                options={[
                  { value: "none", label: t.noSecretary },
                  ...staffOptions.filter((person) =>
                    members.some(
                      (member) => member.employee_id === person.value,
                    ),
                  ),
                ]}
                onChange={(value) =>
                  patch({ secretary_id: value === "none" ? null : value })
                }
              />
            </div>
          </Card>
        </ScreenBlock>
        <ScreenBlock id="committee-quorum" title={t.quorum} defaultWidth="half">
          <Card title={t.quorum}>
            <div className="ak12-stack">
              {numeric(
                t.minVotes,
                policy.quorum,
                1,
                Math.max(1, voting),
                (quorum) => patch({ quorum }),
              )}
              <Switch
                label={t.requireHead}
                checked={policy.require_head}
                onChange={(require_head) => patch({ require_head })}
              />
              <Switch
                label={t.requireFinance}
                checked={policy.require_finance}
                onChange={(require_finance) => patch({ require_finance })}
              />
              <p className="muted">
                {t.quorumHint(
                  policy.quorum,
                  voting,
                  policy.require_head,
                  policy.require_finance,
                )}
              </p>
            </div>
          </Card>
        </ScreenBlock>
        <ScreenBlock
          id="committee-thresholds"
          title={t.thresholds}
          defaultWidth="half"
        >
          <Card title={t.thresholds}>
            <div className="ak12-stack">
              {numeric(
                t.outcomes.introduce,
                policy.introduce_at,
                1,
                100,
                (introduce_at) => patch({ introduce_at }),
              )}
              {numeric(
                t.outcomes.rework,
                policy.rework_at,
                0,
                99,
                (rework_at) => patch({ rework_at }),
              )}
              <p className="muted">{t.rejectBelow(policy.rework_at)}</p>
            </div>
          </Card>
        </ScreenBlock>
        <ScreenBlock
          id="committee-weights"
          title={t.weights}
          defaultWidth="full"
        >
          <Card title={t.weights}>
            <div className="ak12-stack">
              <div className="ak12-fields">
                {criteria.map((criterion) =>
                  numeric(
                    t.criteria[criterion],
                    policy.weights?.[criterion] ?? 0,
                    0,
                    100,
                    (value) =>
                      patch({
                        weights: { ...policy.weights, [criterion]: value },
                      }),
                  ),
                )}
              </div>
              <p>
                {t.totalWeights} · {weights} %
              </p>
            </div>
          </Card>
        </ScreenBlock>
        <ScreenBlock
          id="committee-schedule"
          title={t.schedule}
          defaultWidth="full"
        >
          <Card title={t.schedule}>
            <div className="ak12-stack">
              <MutatingForm
                pending={mutation.isPending}
                disabled={!canSave}
                submit={() => mutation.mutate(policy)}
              >
                <div className="ak12-fields">
                  <Select
                    label={t.dayOfWeek}
                    value={String(policy.weekday)}
                    options={t.weekdays.map((label, index) => ({
                      value: String(index),
                      label,
                    }))}
                    onChange={(value) => patch({ weekday: Number(value) })}
                  />
                  <Input
                    label={`${t.time} · ${settings.timezone}`}
                    type="time"
                    value={policy.local_time.slice(0, 5)}
                    required
                    onChange={(event) =>
                      patch({ local_time: `${event.target.value}:00` })
                    }
                  />
                </div>
              </MutatingForm>
              <SaveStatus mutation={mutation} />
            </div>
          </Card>
        </ScreenBlock>
      </ScreenLayout>
    </>
  );
}
