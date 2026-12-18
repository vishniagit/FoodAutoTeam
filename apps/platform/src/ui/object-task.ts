export type ObjectTask = { title: string; href: string; sku?: string };
export function requestObjectTask(object: ObjectTask) {
  window.dispatchEvent(
    new CustomEvent("platform:object-task", { detail: object }),
  );
}
