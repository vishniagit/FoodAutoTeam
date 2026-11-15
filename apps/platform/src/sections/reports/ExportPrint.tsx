import { useState, type ReactNode } from "react";
import { Button } from "../../ui/primitives";
import { output as t } from "./export-copy";
import "./print.css";

export function download(data: { filename: string; content_base64: string }) {
  const bytes = Uint8Array.from(atob(data.content_base64), (c) =>
    c.charCodeAt(0),
  );
  const url = URL.createObjectURL(
    new Blob([bytes], {
      type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    }),
  );
  const link = document.createElement("a");
  link.href = url;
  link.download = data.filename;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function ExportButton({
  run,
  disabled = false,
  label = t.xlsx,
}: {
  run: () => Promise<{ filename: string; content_base64: string }>;
  disabled?: boolean;
  label?: string;
}) {
  const [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  return (
    <span className="p17-output no-print">
      <Button
        disabled={busy || disabled}
        onClick={async () => {
          setBusy(true);
          setError("");
          try {
            download(await run());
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

export function PrintButton({ disabled = false }: { disabled?: boolean }) {
  return (
    <Button
      className="no-print"
      disabled={disabled}
      onClick={() => window.print()}
    >
      {t.printing}
    </Button>
  );
}

export function PrintArea({
  title,
  period,
  calculatedAt,
  children,
}: {
  title: string;
  period: string;
  calculatedAt?: number | string;
  children: ReactNode;
}) {
  const calculated = calculatedAt
    ? new Date(calculatedAt).toLocaleString("ru-RU")
    : t.empty;
  return (
    <section className="p17-print-area stack">
      <header className="p17-print-heading">
        <h1>{title}</h1>
        <p>
          {t.period}: {period}
        </p>
        {calculatedAt && (
          <p>
            {t.calculated}: {calculated}
          </p>
        )}
      </header>
      {children}
    </section>
  );
}
