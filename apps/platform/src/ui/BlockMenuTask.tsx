import { effectiveRoles } from "../shell/model";
import { useState, type FormEvent } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api } from "../api/client";
import { result } from "../shell/model";
import { useExperience } from "../experience/context";
import { announceTaskCreated } from "../sections/tasks/created";
import { Dialog } from "./overlays";
import { Button, Input } from "./primitives";
import { blockCopy as t } from "./BlockMenu-model";
export default function BlockMenuTask({
  title,
  href,
  close,
}: {
  title: string;
  href: string;
  close: () => void;
}) {
  const experience = useExperience(),
    client = useQueryClient();
  const [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!experience || busy) return;
    const fields = new FormData(event.currentTarget);
    setBusy(true);
    setError("");
    try {
      const task = await result(
        api.POST("/v3/tasks", {
          body: {
            title: String(fields.get("title")),
            role: effectiveRoles(experience.me)[0],
            priority: "normal",
            description: `${t.screen}: ${new URL(href, location.origin).href}`,
          },
        }),
      );
      close();
      await announceTaskCreated(client, task);
    } catch {
      setError(t.failed);
      toast.error(t.failed);
    } finally {
      setBusy(false);
    }
  }
  return (
    <Dialog
      open
      onOpenChange={(open) => {
        if (!open) close();
      }}
      title={t.taskTitle}
      description={href}
    >
      <form className="live-form" onSubmit={(event) => void submit(event)}>
        <Input
          label={t.title}
          name="title"
          defaultValue={title.slice(0, 200)}
          required
          minLength={3}
          maxLength={200}
        />
        {error && <p role="alert">{error}</p>}
        <Button type="submit" variant="primary" disabled={busy}>
          {t.create}
        </Button>
      </form>
    </Dialog>
  );
}
