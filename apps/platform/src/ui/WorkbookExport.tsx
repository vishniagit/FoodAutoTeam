import { useContext, useState } from "react";
import { QueryClientContext } from "@tanstack/react-query";
import { flushTablePreferences } from "./table-preferences";
import { Button } from "./primitives";
import { output as t } from "../i18n/exports";

export const workbookMime =
  "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";
export type WorkbookFile = { filename: string; content_base64: string };
export type BinaryFile = { blob: Blob; response: Response };

export function saveFile(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function responseFilename(response: Response) {
  const header = response.headers.get("Content-Disposition") ?? "";
  const encoded = /filename\*=UTF-8''([^;]+)/i.exec(header)?.[1];
  if (encoded) return decodeURIComponent(encoded);
  const plain = /filename="([^"]+)"/i.exec(header)?.[1];
  if (plain) return plain;
  throw new Error(t.filenameMissing);
}

export function downloadWorkbook(file: WorkbookFile | BinaryFile) {
  if ("blob" in file) {
    saveFile(file.blob, responseFilename(file.response));
  } else {
    saveFile(
      new Blob(
        [Uint8Array.from(atob(file.content_base64), (c) => c.charCodeAt(0))],
        { type: workbookMime },
      ),
      file.filename,
    );
  }
}

export function ExportButton({
  run,
  disabled = false,
  label = t.xlsx,
}: {
  run: () => Promise<WorkbookFile | BinaryFile>;
  disabled?: boolean;
  label?: string;
}) {
  const [busy, setBusy] = useState(false);
  const client = useContext(QueryClientContext);
  const [error, setError] = useState("");
  return (
    <span className="p17-output no-print">
      <Button
        disabled={busy || disabled}
        onClick={async () => {
          setBusy(true);
          setError("");
          try {
            if (client) await flushTablePreferences(client);
            downloadWorkbook(await run());
          } catch (error) {
            setError(error instanceof Error ? error.message : String(error));
          } finally {
            setBusy(false);
          }
        }}
      >
        {busy ? t.busy : label}
      </Button>
      {error && <span role="alert">{error}</span>}
    </span>
  );
}
