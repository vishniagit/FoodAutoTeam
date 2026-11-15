import { type ReactNode } from "react";
import { Button } from "../../ui/primitives";
import { output as t } from "./export-copy";
import "./print.css";

export {
  ExportButton,
  downloadWorkbook as download,
} from "../../ui/WorkbookExport";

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
