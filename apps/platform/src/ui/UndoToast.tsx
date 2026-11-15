import { toast } from "sonner";
import { p24 as t } from "../i18n/p24";
/** Each toast owns its inverse and deadline, including partial bulk successes. */
export function undoToast(
  undo: () => Promise<unknown>,
  until = Date.now() + 10_000,
  label: string = t.changed,
) {
  const duration = Math.max(0, until - Date.now());
  if (!duration) return;
  let busy = false;
  toast.success(label, {
    duration,
    action: {
      label: t.undo,
      onClick: () => {
        if (busy || Date.now() > until) return;
        busy = true;
        void undo().then(
          () => toast.success(t.undone),
          () => toast.error(t.undoFailed),
        );
      },
    },
  });
}
