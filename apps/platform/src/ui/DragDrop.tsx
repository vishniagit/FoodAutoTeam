import { useRef, useState, type DragEvent, type ReactNode } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import { result } from "../shell/model";
import { p24 as t } from "../i18n/p24";
import { validFile, encodedFile } from "./Attachments";
import { Button } from "./primitives";
import { failure } from "./Operations";
import { usePhoneLayout } from "./usePhoneLayout";
import "./interaction.css";
const taskMime = "application/x-slimteam-task",
  productMime = "application/x-slimteam-product";
export type DragTask = {
  id: string;
  version: number;
  role: string;
  title: string;
};
function read<T>(event: DragEvent, mime: string): T | null {
  try {
    const value = JSON.parse(event.dataTransfer.getData(mime));
    return value && typeof value.id === "string" && value.id.length <= 100
      ? (value as T)
      : null;
  } catch {
    return null;
  }
}
export function taskDrag(event: DragEvent, task: DragTask) {
  event.dataTransfer.setData(
    taskMime,
    JSON.stringify({
      id: task.id,
      version: task.version,
      role: task.role,
      title: task.title,
    }),
  );
  event.dataTransfer.effectAllowed = "move";
}
export function productDrag(
  event: DragEvent,
  product: { id: string; name: string; code: string },
) {
  event.dataTransfer.setData(productMime, JSON.stringify(product));
  event.dataTransfer.effectAllowed = "copy";
}
export function productTransfer(transfer: DataTransfer | null): string | null {
  try {
    const item = JSON.parse(transfer?.getData(productMime) || "null");
    return typeof item?.id === "string" && item.id.length <= 100
      ? item.id
      : null;
  } catch {
    return null;
  }
}
export function hasProduct(transfer: DataTransfer | null) {
  return transfer?.types.includes(productMime) ?? false;
}
export function TaskDrop({
  children,
  roles,
  accept,
  disabled,
  hint = true,
}: {
  children: ReactNode;
  roles: string[];
  accept: (task: DragTask) => Promise<unknown>;
  disabled?: boolean;
  hint?: boolean;
}) {
  const [over, setOver] = useState(false),
    [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  return (
    <div
      className="p24-drop"
      data-over={over}
      aria-busy={busy}
      onDragOver={(e) => {
        if (!disabled && !busy && e.dataTransfer.types.includes(taskMime)) {
          e.preventDefault();
          setOver(true);
        }
      }}
      onDragLeave={() => setOver(false)}
      onDrop={(e) => {
        if (!e.dataTransfer.types.includes(taskMime)) return;
        e.preventDefault();
        setOver(false);
        if (disabled || busy) return;
        const task = read<DragTask>(e, taskMime);
        if (
          !task ||
          !roles.includes(task.role) ||
          !Number.isInteger(task.version)
        ) {
          setError(t.failed);
          return;
        }
        setBusy(true);
        setError("");
        void accept(task)
          .catch((e) => setError(failure(e)))
          .finally(() => setBusy(false));
      }}
    >
      {children}
      {!disabled && hint && <small className="muted">{t.dragTask}</small>}
      {busy && <span role="status">{t.working}</span>}
      {error && <p role="alert">{error}</p>}
    </div>
  );
}
export function ProductDrop({
  accept,
  children,
  registryOpen = false,
}: {
  accept: (id: string) => void;
  children?: ReactNode;
  registryOpen?: boolean;
}) {
  const [over, setOver] = useState(false);
  const phone = usePhoneLayout();
  if (!registryOpen || phone) return null;
  return (
    <div
      className="p24-drop"
      data-over={over}
      onDragOver={(e) => {
        if (e.dataTransfer.types.includes(productMime)) {
          e.preventDefault();
          setOver(true);
        }
      }}
      onDragLeave={() => setOver(false)}
      onDrop={(e) => {
        if (!e.dataTransfer.types.includes(productMime)) return;
        e.preventDefault();
        setOver(false);
        const product = read<{ id: string }>(e, productMime);
        if (product) accept(product.id);
      }}
    >
      {children ?? t.dropProduct}
    </div>
  );
}
export function useObjectFileDrop(
  objectType: "task" | "product",
  objectId: string,
) {
  const client = useQueryClient();
  const [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  const guard = useRef(false);
  async function upload(files: File[]) {
    if (guard.current || !files.length) return;
    guard.current = true;
    setBusy(true);
    setError("");
    try {
      const read = () =>
        result(
          api.GET("/v3/files/{object_type}/{object_id}", {
            params: { path: { object_type: objectType, object_id: objectId } },
          }),
        );
      let state = await read();
      if (!state.can_upload) throw new Error(t.uploadDenied);
      for (const file of files)
        if (!validFile(file, state.types, state.max_bytes))
          throw new Error(`${t.failed}: ${file.name}`);
      for (const file of files) {
        await result(
          api.POST("/v3/files/{object_type}/{object_id}", {
            params: { path: { object_type: objectType, object_id: objectId } },
            body: {
              object_version: state.object_version,
              file_name: file.name,
              mime_type: file.type,
              content_base64: await encodedFile(file),
              note: "",
            },
          }),
        );
        state = await read();
      }
    } catch (e) {
      setError(
        e instanceof Error && !/^\d+$/.test(e.message) ? e.message : failure(e),
      );
    } finally {
      guard.current = false;
      setBusy(false);
      await Promise.all(
        [
          ["platform", "attachments", objectType, objectId],
          ["platform", objectType === "task" ? "tasks" : "products"],
        ].map((queryKey) => client.invalidateQueries({ queryKey })),
      );
    }
  }
  return {
    handlers: {
      onDragOver: (e: DragEvent) => {
        if (e.dataTransfer.types.includes("Files")) e.preventDefault();
      },
      onDrop: (e: DragEvent) => {
        if (!e.defaultPrevented && e.dataTransfer.types.includes("Files")) {
          e.preventDefault();
          e.stopPropagation();
          void upload([...e.dataTransfer.files]);
        }
      },
    },
    state: (
      <>
        {busy && <small role="status">{t.working}</small>}
        {error && <small role="alert">{error}</small>}
      </>
    ),
  };
}
export function ReorderList<T>({
  items,
  label,
  render,
  onChange,
  disabled = false,
}: {
  items: T[];
  label: string;
  render: (item: T, index: number) => ReactNode;
  onChange: (items: T[]) => unknown;
  disabled?: boolean;
}) {
  const [dragged, setDragged] = useState<number>();
  const [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  const guard = useRef(false);
  function move(from: number, to: number) {
    if (
      disabled ||
      guard.current ||
      from === to ||
      to < 0 ||
      to >= items.length
    )
      return;
    const next = [...items];
    const [item] = next.splice(from, 1);
    next.splice(to, 0, item);
    guard.current = true;
    setBusy(true);
    setError("");
    Promise.resolve()
      .then(() => onChange(next))
      .catch(() => setError(t.failed))
      .finally(() => {
        guard.current = false;
        setBusy(false);
      });
  }
  return (
    <>
      <ol aria-label={label} aria-busy={busy}>
        {items.map((item, i) => (
          <li
            key={i}
            draggable={!disabled && !busy}
            onDragStart={(e) => {
              e.stopPropagation();
              e.dataTransfer.setData("application/x-slimteam-order", String(i));
              setDragged(i);
            }}
            onDragEnd={() => setDragged(undefined)}
            onDragOver={(e) => {
              if (!disabled && !busy && dragged !== undefined)
                e.preventDefault();
            }}
            onDrop={(e) => {
              if (dragged === undefined) return;
              e.preventDefault();
              e.stopPropagation();
              move(dragged, i);
              setDragged(undefined);
            }}
          >
            {render(item, i)}
            <span className="row">
              <Button
                type="button"
                disabled={disabled || busy || i === 0}
                aria-label={`${t.up}: ${i + 1}`}
                onClick={() => move(i, i - 1)}
              >
                {t.up}
              </Button>
              <Button
                type="button"
                disabled={disabled || busy || i === items.length - 1}
                aria-label={`${t.down}: ${i + 1}`}
                onClick={() => move(i, i + 1)}
              >
                {t.down}
              </Button>
            </span>
          </li>
        ))}
      </ol>
      {busy && <small role="status">{t.working}</small>}
      {error && <p role="alert">{error}</p>}
    </>
  );
}
