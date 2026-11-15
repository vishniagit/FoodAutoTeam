export function statusTone(
  status: string,
): "neutral" | "info" | "warning" | "success" | "danger" {
  if (["done", "completed", "answered", "dry_run_ok"].includes(status))
    return "success";
  if (["failed", "verify_failed", "error"].includes(status)) return "danger";
  if (["blocked", "review", "needs_review"].includes(status)) return "warning";
  if (["doing", "in_progress", "running"].includes(status)) return "info";
  return "neutral";
}
