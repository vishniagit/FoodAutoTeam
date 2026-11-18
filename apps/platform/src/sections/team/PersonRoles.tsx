import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "../../api/client";
import { result, sessionKey } from "../../shell/model";
import { Button, Checkbox } from "../../ui/primitives";
import { Failure, State } from "../../ui/Operations";
import { e13Team as t } from "../../i18n/e13";
import type { Person } from "./model";
import { teamKey } from "./model";
export default function PersonRoles({
  person,
  saved,
  roles,
  changed,
}: {
  person: Person;
  saved: () => void;
  roles: string[];
  changed: (roles: string[]) => void;
}) {
  const client = useQueryClient();
  const query = useQuery({
    queryKey: ["platform", "role-policies"],
    queryFn: () => result(api.GET("/v3/settings/roles")),
  });
  const mutation = useMutation({
    mutationFn: () =>
      result(
        api.PUT("/v3/team/people/{identity}/roles", {
          params: { path: { identity: person.id } },
          body: { roles, version: person.version ?? 1 },
        }),
      ),
    onSuccess: async () => {
      await Promise.all([
        client.invalidateQueries({ queryKey: teamKey }),
        client.invalidateQueries({ queryKey: sessionKey }),
        client.invalidateQueries({ queryKey: ["platform", "role-policies"] }),
      ]);
      saved();
    },
  });
  return (
    <form
      className="stack dashboard-gap"
      onSubmit={(e) => {
        e.preventDefault();
        mutation.mutate();
      }}
    >
      <State query={query} />
      <fieldset className="stack dashboard-gap e13-person-roles">
        <legend>{t.role}</legend>
        {query.data?.roles
          .filter((r) => !r.archived && r.code !== "viewer")
          .map((role) => (
            <div key={role.code}>
              <Checkbox
                showLabel
                label={`${role.label}${role.builtin ? "" : ` (${t.basedOn}${role.base_label})`}`}
                checked={roles.includes(role.code)}
                onChange={(checked) =>
                  changed(
                    checked
                      ? [...roles, role.code]
                      : roles.filter((r) => r !== role.code),
                  )
                }
              />
            </div>
          ))}
      </fieldset>
      <Failure error={mutation.error} />
      <Button
        type="submit"
        variant="primary"
        disabled={!roles.length || mutation.isPending}
      >
        {t.save}
      </Button>
    </form>
  );
}
