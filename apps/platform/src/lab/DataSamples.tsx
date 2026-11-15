import { DataTable, Kanban } from "../ui/data";
import { Money } from "../ui/primitives";
import { msg } from "../i18n/ru";
import { data } from "./content";

export function TableSample() {
  return (
    <DataTable
      data={data.products.slice(0, 2)}
      caption={msg("primer_tablicy")}
      columns={[
        { accessorKey: "name", header: msg("tovar") },
        {
          accessorKey: "price",
          header: msg("cena"),
          cell: ({ row }) => <Money value={row.original.price} />,
        },
      ]}
    />
  );
}
export function KanbanSample() {
  return (
    <Kanban
      items={data.tasks.slice(0, 2)}
      columns={[msg("v_rabote"), msg("gotovo")]}
      groupBy={(t) => t.status}
      render={(t) => <strong>{t.title}</strong>}
    />
  );
}
