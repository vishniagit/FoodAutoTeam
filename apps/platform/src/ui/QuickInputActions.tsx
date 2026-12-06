import { api } from "../api/client";
import { ApiError, result } from "../api/result";
import { Failure, record, text } from "./Operations";
import { quickInput as t } from "../i18n/in1-copy";
import { ExportButton } from "./WorkbookExport";
import { Button } from "./primitives";
import "./quick-input.css";

export const inputPaths = {
  procurement: "/supply?tab=parameters&missing=true",
  costs: "/finance?tab=costs&missing=true",
};

export function InputTemplate({ target }: { target: keyof typeof inputPaths }) {
  return (
    <ExportButton
      label={target === "procurement" ? t.parameterTemplate : t.costTemplate}
      run={() =>
        target === "procurement"
          ? result(api.GET("/v3/imports/templates/missing-procurement"))
          : result(api.GET("/v3/imports/templates/missing-costs"))
      }
    />
  );
}

export function InputAction({
  target,
  fromHome = false,
}: {
  target: keyof typeof inputPaths;
  fromHome?: boolean;
}) {
  const bulkParameters = fromHome && target === "procurement";
  const label = fromHome
    ? bulkParameters
      ? t.bulkParameters
      : t.bulkCosts
    : target === "procurement"
      ? t.importParameters
      : t.importCosts;
  return (
    <Button asChild>
      <a
        href={
          bulkParameters
            ? `${inputPaths.procurement}&bulk=true`
            : `/settings?tab=import&target=${target}`
        }
      >
        {label}
      </a>
    </Button>
  );
}

export function ParameterConflict({ error }: { error: unknown }) {
  const detail =
    error instanceof ApiError && error.status === 409
      ? record(error.detail)
      : {};
  if (!detail.message) return <Failure error={error} />;
  return (
    <div role="alert">
      <p>{text(detail.message)}</p>
      {Array.isArray(detail.products) && detail.products.length > 0 && (
        <ul>
          {detail.products.map((code) => (
            <li key={String(code)}>{String(code)}</li>
          ))}
        </ul>
      )}
    </div>
  );
}
