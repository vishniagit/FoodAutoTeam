import { effectiveRoles } from "../../shell/model";
import { FormSection } from "../../ui/primitives";
import { useState } from "react";
import { api } from "../../api/client";
import type { Me } from "../../shell/model";
import { Button, Input, Select } from "../../ui/primitives";
import { Dialog } from "../../ui/overlays";
import { t } from "./copy";
import { canWrite, tableKey, type Table } from "./model";
import { response, useAction } from "./shared";

const roles = ["head", "marketplace_manager", "designer", "viewer"];

export function TableSettings({
  table,
  me,
  close,
}: {
  table: Table;
  me: Me;
  close: () => void;
}) {
  const [name, setName] = useState(table.name),
    [description, setDescription] = useState(table.description ?? ""),
    [access, setAccess] = useState(
      table.acl?.read?.length ? "team" : "private",
    );
  const action = useAction(tableKey),
    owner = table.owner === me.id || effectiveRoles(me).includes("admin");
  return (
    <Dialog
      open
      onOpenChange={(value) => {
        if (!value) close();
      }}
      title={t.settings}
      description={table.name}
    >
      <form
        className="stack"
        onSubmit={(e) => {
          e.preventDefault();
          void action.run(
            () =>
              response(
                api.PATCH("/v3/tables/{identity}", {
                  params: { path: { identity: table.id } },
                  body: {
                    name,
                    description,
                    version: table.version,
                    acl: owner
                      ? access === "team"
                        ? {
                            read: roles,
                            write: roles.filter((r) => r !== "viewer"),
                          }
                        : { read: [], write: [] }
                      : table.acl,
                  },
                }),
              ),
            close,
          );
        }}
      >
        <FormSection>
          <Input
            label={t.name}
            required
            value={name}
            onChange={(e) => setName(e.target.value)}
            disabled={!canWrite(table, me)}
          />
          <Input
            label={t.description}
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            disabled={!canWrite(table, me)}
          />
          {owner && (
            <Select
              label={t.access}
              hint="«Для команды» открывает таблицу доступным ролям компании. Ссылка сама по себе доступ не выдаёт."
              value={access}
              onChange={setAccess}
              options={[
                { value: "private", label: t.private },
                { value: "team", label: t.team },
              ]}
            />
          )}
          <Button disabled={action.busy || !canWrite(table, me)}>
            {t.save}
          </Button>
        </FormSection>
      </form>
    </Dialog>
  );
}
