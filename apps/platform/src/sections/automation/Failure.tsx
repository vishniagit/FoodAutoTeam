import { ApiError } from "../../shell/model";
import { k10 as t } from "./copy";
export function K10Failure({ error }: { error: unknown }) {
  if (!error) return null;
  return (
    <p role="alert" className="k10-error">
      {error instanceof ApiError && error.status === 409
        ? t.conflict
        : error instanceof Error &&
            error.message &&
            !/^\d+$/.test(error.message)
          ? error.message
          : t.failed}
    </p>
  );
}
