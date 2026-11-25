import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api } from "../../api/client";
import type { Me } from "../../shell/model";
import type { StatusChange } from "./status-model";
import { s } from "./status-copy";

// S7 responses have no response_model yet. Keep the unknown boundary here and
// validate the fields used by the UI; all requests still use the generated client.
function record(value: unknown): Record<string, unknown> {
  if (!value || typeof value !== "object" || Array.isArray(value))
    throw Error(s.invalidResponse);
  return value as Record<string, unknown>;
}
function string(value: unknown): string {
  if (typeof value !== "string") throw Error(s.invalidResponse);
  return value;
}
const nullable = (value: unknown) => (value == null ? null : string(value));
function array(value: unknown): unknown[] {
  if (!Array.isArray(value)) throw Error(s.invalidResponse);
  return value;
}
function number(value: unknown): number {
  if (typeof value !== "number") throw Error(s.invalidResponse);
  return value;
}
async function response(
  promise: Promise<{ data?: unknown; error?: unknown; response: Response }>,
) {
  const { data, error, response } = await promise;
  if (!response.ok) {
    // openapi-fetch has already read the body into `error`; the response can't be read again.
    const detail =
      error && typeof error === "object" && !Array.isArray(error)
        ? (error as Record<string, unknown>).detail
        : undefined;
    const message =
      typeof detail === "string"
        ? detail
        : Array.isArray(detail)
          ? detail.map((item) => string(record(item).msg)).join("; ")
          : s.failed;
    throw Error(message);
  }
  return record(data);
}
export function useStatusReasons(me: Me) {
  return useQuery({
    queryKey: ["platform", "products", "status-reasons", me.id],
    queryFn: async () => {
      const data = await response(
        api.GET("/v3/products/catalog/status-reasons"),
      );
      return array(data.reasons).map((item) => {
        const r = record(item);
        return { id: string(r.id), label: string(r.label) };
      });
    },
    staleTime: 300_000,
  });
}
export function useStatusHistory(id: string, me: Me) {
  return useQuery({
    queryKey: ["platform", "products", "status-history", id, me.id],
    queryFn: async () => {
      const data = await response(
        api.GET("/v3/products/catalog/items/{identity}/status-history", {
          params: { path: { identity: id } },
        }),
      );
      const current = record(data.current);
      return {
        current: {
          status: string(current.status),
          label: string(current.label),
          reason: nullable(current.reason),
          reason_label: nullable(current.reason_label),
          note: nullable(current.note),
          resume_on: nullable(current.resume_on),
        },
        items: array(data.items).map((item) => {
          const r = record(item);
          return {
            at: string(r.at),
            from_label: string(r.from_label),
            to_label: string(r.to_label),
            reason_label: nullable(r.reason_label),
            note: nullable(r.note),
            resume_on: nullable(r.resume_on),
            actor: string(r.actor),
          };
        }),
      };
    },
  });
}
export function useCandidates(me: Me) {
  return useQuery({
    queryKey: ["platform", "products", "switch-off-candidates", me.id],
    queryFn: async () => {
      const data = await response(
        api.GET("/v3/products/catalog/switch-off-candidates", {
          params: { query: { days: 60 } },
        }),
      );
      const identity = (r: Record<string, unknown>) => ({
        id: string(r.id),
        code: string(r.code),
        name: string(r.name),
      });
      return {
        idle: array(data.idle).map((item) => {
          const r = record(item);
          return {
            ...identity(r),
            last_sale: nullable(r.last_sale),
            stock: number(r.stock),
          };
        }),
        resume_due: array(data.resume_due).map((item) => {
          const r = record(item);
          return {
            ...identity(r),
            resume_on: string(r.resume_on),
            reason_label: nullable(r.reason_label),
          };
        }),
      };
    },
    staleTime: 60_000,
  });
}
export async function changeStatus(body: StatusChange) {
  const data = await response(
    api.POST("/v3/products/catalog/status", { body }),
  );
  return {
    changed: number(data.changed),
    items: array(data.items).map((item) => {
      const r = record(item);
      if (typeof r.changed !== "boolean") throw Error(s.invalidResponse);
      return { id: string(r.id), status: string(r.status), changed: r.changed };
    }),
  };
}
export function useStatusChange() {
  const client = useQueryClient();
  const refresh = () => {
    for (const section of [
      "products",
      "insights",
      "tasks",
      "myday",
      "day",
      "autopilot",
      "supply",
      "sales",
      "factory",
      "search",
    ]) {
      void client.invalidateQueries({ queryKey: ["platform", section] });
    }
  };
  return useMutation({
    mutationFn: changeStatus,
    onSuccess: (data, body) => {
      refresh();
      if (body.status === "active") {
        toast.success(s.restored(data.changed), {
          description: data.items.some(
            (item) => item.changed && item.status === "draft",
          )
            ? s.draftReturned
            : undefined,
        });
      } else {
        const ids = data.items
          .filter((item) => item.changed)
          .map((item) => item.id);
        toast.success(s.changed(data.changed), {
          description: s.undoHint,
          duration: 10_000,
          action: ids.length
            ? {
                label: s.undo,
                onClick: () => {
                  void changeStatus({ ids, status: "active" })
                    .then((restored) => {
                      refresh();
                      toast.success(s.restored(restored.changed), {
                        description: restored.items.some(
                          (item) => item.changed && item.status === "draft",
                        )
                          ? s.draftReturned
                          : undefined,
                      });
                    })
                    .catch((error: Error) => toast.error(error.message));
                },
              }
            : undefined,
        });
      }
    },
    onError: (error: Error) => toast.error(error.message),
  });
}
