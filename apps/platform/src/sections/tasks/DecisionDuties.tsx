import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../api/client";
import type { components } from "../../api/schema";
import { result } from "../../shell/model";
import { Card, Switch } from "../../ui/primitives";
import { Failure, State } from "../../ui/Operations";
import { f3 as t } from "../autopilot/f3-copy";
const key = ["platform", "decision-policies"];
export default function DecisionDuties() {
  const client = useQueryClient();
  const query = useQuery({
    queryKey: key,
    queryFn: () => result(api.GET("/v3/tasks/tools/decision-policies")),
  });
  const save = useMutation({
    mutationFn: ({
      kind,
      body,
    }: {
      kind: string;
      body: components["schemas"]["apps__api__domains__approval_policies__PolicyInput"];
    }) =>
      result(
        api.PUT("/v3/tasks/tools/decision-policies/{kind}", {
          params: { path: { kind } },
          body,
        }),
      ),
    onSuccess: () => client.invalidateQueries({ queryKey: key }),
  });
  return (
    <Card title={t.duties}>
      <p>{t.dutiesHint}</p>
      <State query={query} />
      <Failure error={save.error} />
      {query.data?.items
        .filter((p) => p.object_type in t.policyNames)
        .map((policy) => (
          <div key={policy.object_type}>
            <strong>
              {t.policyNames[policy.object_type as keyof typeof t.policyNames]}
            </strong>
            <fieldset disabled={!query.data?.can_configure || save.isPending}>
              <Switch
                label={t.forbidSelf}
                checked={policy.forbid_self_decision ?? true}
                onChange={(value) => {
                  const { object_type, allowed_roles: _, ...body } = policy;
                  void _;
                  save.mutate({
                    kind: object_type,
                    body: { ...body, forbid_self_decision: value },
                  });
                }}
              />
            </fieldset>
          </div>
        ))}
    </Card>
  );
}
