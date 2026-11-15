import modelUrl from "./fixtures/real/model.json?url";
import type model from "./fixtures/real/model.json";
export type SnapshotModel = typeof model;
let loaded: SnapshotModel | undefined;
export const data = new Proxy({} as SnapshotModel, {
  get(_target, key) {
    if (!loaded) throw Error("Snapshot not loaded");
    return Reflect.get(loaded, key);
  },
});
export async function loadSnapshot() {
  const response = await fetch(modelUrl, { credentials: "same-origin" });
  if (!response.ok) throw Error("Snapshot unavailable");
  loaded = (await response.json()) as SnapshotModel;
}
const photos = import.meta.glob<string>("./fixtures/real/photos/*.webp", {
  eager: true,
  query: "?url",
  import: "default",
});
export function photoUrl(file: string | null | undefined) {
  return file ? photos[`./fixtures/real/photos/${file}`] : undefined;
}
