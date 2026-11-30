import { effectiveRoles } from "../../shell/model";
import { FormSection } from "../../ui/primitives";
import { useState } from "react";
import { api } from "../../api/client";
import type { Me } from "../../shell/model";
import { Button, Input, Select } from "../../ui/primitives";
import { Dialog } from "../../ui/overlays";
import { t } from "./copy";
import { canWrite, tableKey, type Detail } from "./model";
import { response, useAction } from "./shared";
import { roles } from "./TableScreen";

export function TableSettings({
  table,
  me,
  close,
}: {
  table: Detail;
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
      title={t.rename}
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
          {owner && table.source_kind !== "system" && (
            <Button
              type="button"
              variant="danger"
              disabled={action.busy}
              onClick={() => {
                if (window.confirm(t.confirmDelete))
                  void action.run(
                    () =>
                      response(
                        api.DELETE("/v3/tables/{identity}", {
                          params: { path: { identity: table.id } },
                          body: { version: table.version },
                        }),
                      ),
                    () => {
                      location.assign("/tables");
                    },
                  );
              }}
            >
              {t.remove}
            </Button>
          )}
        </FormSection>
      </form>
    </Dialog>
  );
}
