import { useContext, type HTMLAttributes, type Ref, type ComponentProps } from "react";
import { type ColumnDef } from "@tanstack/react-table";
import { useRegistryTableState } from "./table-preferences";
import { QueryClientContext } from "@tanstack/react-query";
import {
  CustomFieldFilters,
  CustomFieldValue,
  useCustomFields,
  useCustomValues,
  matchesCustomFilters,
} from "./CustomFields";
import { entityForTable, objectId } from "./custom-field-model";
import type { Entity } from "./customization-api";
import { q9 } from "../i18n/q9";
import "./customization.css";
import "./table-settings.css";
import { BaseDataTable } from "./BaseDataTable";

export type DataRowProps = HTMLAttributes<HTMLTableRowElement> & {
  ref?: Ref<HTMLTableRowElement>;
};

export function DataTable<T>({
  serverCustomFilters = false,
  ...props
}: ComponentProps<typeof BaseDataTable<T>> & { serverCustomFilters?: boolean }) {
  const client = useContext(QueryClientContext),
    entity = entityForTable(props.tableId ?? "");
  return client && entity ? (
    <CustomRegistryTable {...props} entity={entity} serverCustomFilters={serverCustomFilters} />
  ) : (
    <BaseDataTable {...props} />
  );
}

function CustomRegistryTable<T>({
  entity,
  serverCustomFilters,
  ...props
}: ComponentProps<typeof BaseDataTable<T>> & { entity: Entity; serverCustomFilters: boolean }) {
  const fields = useCustomFields(entity),
    values = useCustomValues(
      entity,
      props.data.map(objectId),
      !!fields.data?.items.length,
    ),
    prefs = useRegistryTableState(props.tableId!);
  const filters = prefs.state.customFilters ?? [];
  const columns: ColumnDef<T>[] = [
    ...props.columns,
    ...(fields.data?.items ?? []).map((field) => ({
      id: `cf_${field.key}`,
      header: field.label,
      size: 160,
      meta: { numeric: field.type === "number" },
      accessorFn: (row: T) => {
        const value = values.items[objectId(row)]?.[field.key]?.value;
        return field.type === "number" && value != null ? Number(value) : value;
      },
      cell: ({ row }: { row: { original: T } }) => (
        <CustomFieldValue
          field={field}
          entry={values.items[objectId(row.original)]?.[field.key]}
        />
      ),
    })),
  ];
  const data = serverCustomFilters ? props.data : props.data.filter((row) =>
    matchesCustomFilters(
      values.items[objectId(row)] ?? {},
      fields.data?.items ?? [],
      filters,
    ),
  );
  return (
    <BaseDataTable
      {...props}
      data={data}
      columns={columns}
      defaultVisible={
        props.defaultVisible ??
        props.columns
          .slice(0, 7)
          .map(
            (column, index) =>
              column.id ??
              ("accessorKey" in column
                ? String(column.accessorKey)
                : typeof column.header === "string"
                  ? column.header
                  : `column-${index}`),
          )
      }
      toolbar={
        <>
          {props.toolbar}
          <CustomFieldFilters
            fields={fields.data?.items ?? []}
            filters={filters}
            serverFiltered={serverCustomFilters}
            change={(customFilters) => prefs.save({ customFilters })}
          />
          {(fields.error || values.error) && (
            <span role="alert">{(fields.error || values.error)?.message}</span>
          )}
          {values.pending && <span role="status">{q9.pending}</span>}
        </>
      }
    />
  );
}

export { Kanban } from "./Kanban";
export { VirtualTaskList } from "./VirtualTaskList";
