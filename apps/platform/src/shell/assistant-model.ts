export type Message = {
  id: string;
  role: string;
  text: string;
  rating: number | null;
};
export type Conversation = { id: string; title: string };
export const object = (value: unknown): Record<string, unknown> =>
  value !== null && typeof value === "object" && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : {};
export const string = (value: unknown) =>
  typeof value === "string" ? value : "";
export function messages(value: unknown): Message[] {
  return (Array.isArray(value) ? value : [])
    .map((raw) => {
      const row = object(raw);
      return {
        id: string(row.id),
        role: string(row.role),
        text: string(row.text),
        rating: row.rating === 1 || row.rating === -1 ? row.rating : null,
      };
    })
    .filter((row) => row.id && ["user", "assistant"].includes(row.role));
}
export function conversations(value: unknown): Conversation[] {
  return (Array.isArray(value) ? value : [])
    .map((raw) => {
      const row = object(raw);
      return { id: string(row.id), title: string(row.title) };
    })
    .filter((row) => row.id);
}
export function safeMarkdownLink(href: string) {
  return /^(https?:\/\/|\/(?!\/))[^\s\\]*$/i.test(href) ? href : undefined;
}
// AskInput accepts page, not sections. The server derives permitted help sections itself.
export function assistantPage(path: string) {
  return /^\/[\w\-/.]{0,199}$/.test(path)
    ? path
    : `/${path.split("/")[1] || "home"}`;
}
