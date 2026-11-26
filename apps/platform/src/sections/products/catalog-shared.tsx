import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api } from "../../api/client";
import { Input, Select, Button } from "../../ui/primitives";
import { c } from "./catalog-copy";
import { catalogResult } from "./catalog-model";
export function useCatalogMutation<T>(
  action: (value: T) => Promise<unknown>,
  done?: () => void,
  message: string | null = c.saved,
) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: action,
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ["platform", "products"] });
      void client.invalidateQueries({ queryKey: ["platform", "factory"] });
      void client.invalidateQueries({ queryKey: ["platform", "myday"] });
      void client.invalidateQueries({ queryKey: ["platform", "tasks"] });
      for (const section of [
        "sales",
        "finance",
        "reports",
        "tables",
        "supply",
        "feedback",
        "autopilot",
        "marketplace-analytics",
      ]) {
        void client.invalidateQueries({ queryKey: ["platform", section] });
      }
      if (message) toast.success(message);
      done?.();
    },
    onError: (error: Error) => toast.error(error.message),
  });
}
export function ChoicePicker({
  value,
  onChange,
  initial,
}: {
  value: string;
  onChange: (value: string) => void;
  initial?: { id: string; name: string };
}) {
  const [q, setQ] = useState("");
  const [offset, setOffset] = useState(0);
  const query = useQuery({
    queryKey: ["platform", "products", "catalog", "choices", q, offset],
    queryFn: () =>
      catalogResult(
        api.GET("/v3/products/catalog/choices", {
          params: { query: { q, offset } },
        }),
      ),
  });
  return (
    <div className="stack">
      <Input
        label={c.searchSku}
        value={q}
        onChange={(e) => {
          setQ(e.target.value);
          setOffset(0);
        }}
      />
      <Select
        label={c.target}
        value={value || "none"}
        onChange={(v) => onChange(v === "none" ? "" : v)}
        options={[
          { value: "none", label: c.choose },
          ...(initial && !query.data?.items.some((s) => s.id === initial.id)
            ? [{ value: initial.id, label: initial.name }]
            : []),
          ...(query.data?.items.map((s) => ({
            value: s.id,
            label: `${s.code} · ${s.name}`,
          })) ?? []),
        ]}
      />
      <div className="inline">
        {offset > 0 && (
          <Button type="button" onClick={() => setOffset(offset - 100)}>
            {c.previous}
          </Button>
        )}
        {query.data?.has_more && (
          <Button type="button" onClick={() => setOffset(offset + 100)}>
            {c.next}
          </Button>
        )}
      </div>
      {query.error && <p role="alert">{query.error.message}</p>}
    </div>
  );
}
