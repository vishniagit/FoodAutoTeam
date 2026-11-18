import { FormSection } from "../../ui/primitives";
import { Textarea } from "../../ui/primitives";
import AIColumnFields from "./AIColumnFields";
import { a9 } from "../../i18n/a9";
import { useState } from "react";
import { api } from "../../api/client";
import { Button, Input, Select, Switch } from "../../ui/primitives";
import { Dialog } from "../../ui/overlays";
import { t, t21 } from "./copy";
import { tableKey, choices, type Column, type Detail } from "./model";
import { response, useAction } from "./shared";
export default function ColumnDialog({
  table,
  column,
  close,
}: {
  table: Detail;
  column?: Column;
  close: () => void;
}) {
  const [key, setKey] = useState(column?.key ?? ""),
    [title, setTitle] = useState(column?.title ?? ""),
    [type, setType] = useState<NonNullable<Column["type"]>>(
      column?.type ?? "text",
    );
  const [width, setWidth] = useState(column?.width ?? 160),
    [hidden, setHidden] = useState(column?.hidden ?? false);
  const [config, setConfig] = useState<Record<string, unknown>>(
      column?.config ?? {},
    ),
    [options, setOptions] = useState(column ? choices(column).join("\n") : "");
  const action = useAction(tableKey);
  const update = (name: string, value: unknown) =>
    setConfig((v) => ({ ...v, [name]: value }));
  const { fields_text: _draft, ...stored } = config;
  void _draft;
  const kind = String(config.kind ?? "custom");
  const body = {
    key,
    title,
    type,
    width,
    hidden,
    position: column?.position ?? table.columns.length,
    config: {
      ...(type === "link" ? { target: "product" } : {}),
      ...stored,
      ...(["select", "multiselect"].includes(type) ||
      (type === "ai" &&
        (["classify", "tags"].includes(kind) ||
          (kind === "custom" && config.result_type === "select")))
        ? {
            choices: options
              .split("\n")
              .map((v) => v.trim())
              .filter(Boolean),
          }
        : {}),
    },
  };
  return (
    <Dialog
      open
      onOpenChange={(value) => {
        if (!value) close();
      }}
      title={column ? t.columns : t.addColumn}
      description={t.promptHint}
    >
      <form
        className="stack"
        onSubmit={(event) => {
          event.preventDefault();
          void action.run(
            () =>
              column
                ? response(
                    api.PATCH("/v3/tables/{identity}/columns/{column_id}", {
                      params: {
                        path: { identity: table.id, column_id: column.id },
                      },
                      body: { ...body, version: column.version },
                    }),
                  )
                : response(
                    api.POST("/v3/tables/{identity}/columns", {
                      params: { path: { identity: table.id } },
                      body,
                    }),
                  ),
            close,
          );
        }}
      >
        <FormSection>
          <div className="p89-fields">
            <Input
              label={t.key}
              pattern="[a-zA-Z][a-zA-Z0-9_]{0,63}"
              value={key}
              disabled={!!column}
              required
              onChange={(e) => setKey(e.target.value)}
            />
            <Input
              label={t.name}
              value={title}
              required
              maxLength={200}
              onChange={(e) => setTitle(e.target.value)}
            />
            <Select
              label={t.type}
              value={type}
              onChange={(v) => {
                setType(v as typeof type);
                setConfig({});
              }}
              options={Object.entries(t.types).map(([value, label]) => ({
                value,
                label,
              }))}
            />
            <Input
              label={t.width}
              type="number"
              min={40}
              max={2000}
              value={width}
              onChange={(e) => setWidth(Number(e.target.value))}
            />
          </div>
          <Switch label={t.hidden} checked={hidden} onChange={setHidden} />
          {type === "formula" && (
            <Input
              label={t.expression}
              hint={a9.formulaHint}
              value={String(config.expression ?? "")}
              onChange={(e) => update("expression", e.target.value)}
              required
              aria-invalid={!!action.error}
            />
          )}
          {type === "formula" && (
            <Select
              label={t21.reportType}
              value={String(config.report_type ?? "auto")}
              onChange={(v) =>
                setConfig((c) => {
                  const { report_type: _old, ...rest } = c;
                  void _old;
                  return v === "auto" ? rest : { ...rest, report_type: v };
                })
              }
              options={Object.entries(t21.reportTypes).map(
                ([value, label]) => ({
                  value,
                  label,
                }),
              )}
            />
          )}
          {type === "ai" && (
            <AIColumnFields
              config={config}
              columns={table.columns.filter((c) => c.key !== key)}
              options={options}
              setOptions={setOptions}
              change={setConfig}
            />
          )}
          {["select", "multiselect"].includes(type) && (
            <Textarea
              label={t.choices}
              value={options}
              rows={4}
              required
              onChange={(e) => setOptions(e.target.value)}
            />
          )}
          {type === "link" && (
            <>
              <Select
                label={t.linkTarget}
                value={String(config.target ?? "product")}
                onChange={(v) => update("target", v)}
                options={Object.entries(t.targets).map(([value, label]) => ({
                  value,
                  label,
                }))}
              />
              <Input
                label={t.linkedTable}
                value={String(config.table_id ?? "")}
                onChange={(e) => update("table_id", e.target.value)}
              />
            </>
          )}
          {type === "lookup" && (
            <>
              <Input
                label={t.linkColumn}
                value={String(config.link_column ?? "")}
                onChange={(e) => update("link_column", e.target.value)}
                required
              />
              <Input
                label={t.lookupField}
                value={String(config.field ?? "")}
                onChange={(e) => update("field", e.target.value)}
                required
              />
            </>
          )}
          {action.error && <p role="alert">{action.error}</p>}
          <Button variant="primary" disabled={action.busy}>
            {t.save}
          </Button>
          {column && (
            <Button
              type="button"
              variant="danger"
              disabled={action.busy}
              onClick={() =>
                void action.run(
                  () =>
                    response(
                      api.DELETE("/v3/tables/{identity}/columns/{column_id}", {
                        params: {
                          path: { identity: table.id, column_id: column.id },
                        },
                        body: { version: column.version },
                      }),
                    ),
                  close,
                )
              }
            >
              {t.remove}
            </Button>
          )}
        </FormSection>
      </form>
    </Dialog>
  );
}
