import { effectiveRoles } from "../../shell/model";
import type { Me } from "../../shell/model";
export const adminKey = ["platform", "admin"] as const;
export const isAdmin = (me: Pick<Me, "roles" | "permissions">) =>
  effectiveRoles(me).includes("admin") && me.permissions.includes("team.write");
export function toggleValue<T extends string>(
  values: T[],
  value: T,
  checked: boolean,
): T[] {
  return checked
    ? [...new Set([...values, value])]
    : values.filter((v) => v !== value);
}
export function parseObject(value: string): Record<string, unknown> {
  const parsed: unknown = JSON.parse(value);
  if (!parsed || typeof parsed !== "object" || Array.isArray(parsed))
    throw new Error("JSON object required");
  return parsed as Record<string, unknown>;
}
export function fileBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () => reject(reader.error);
    reader.onload = () => resolve(String(reader.result).split(",")[1]);
    reader.readAsDataURL(file);
  });
}
