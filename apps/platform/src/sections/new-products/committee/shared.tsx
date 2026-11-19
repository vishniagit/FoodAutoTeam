import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent, type ReactNode } from "react";
import { ak12 as t } from "../../../i18n/ak12";
import { AiProgress } from "../../../ui/AiProgress";
import { Button, ButtonGroup, Input } from "../../../ui/primitives";
import { committeeKey, inputInstant, localDate } from "./model";

export function Load({
  pending,
  error,
  retry,
}: {
  pending: boolean;
  error: unknown;
  retry: () => unknown;
}) {
  if (pending) return <AiProgress phase="running" label={t.loading} />;
  if (!error) return null;
  return (
    <div className="stack" role="alert">
      <p>{error instanceof Error ? error.message : t.refresh}</p>
      <div>
        <Button onClick={() => void retry()}>{t.refresh}</Button>
      </div>
    </div>
  );
}

export function useCommitteeMutation<T, V>(
  mutationFn: (value: V) => Promise<T>,
  success?: (data: T) => void,
) {
  const client = useQueryClient();
  return useMutation({
    mutationFn,
    onSuccess: async (data) => {
      await Promise.all([
        client.invalidateQueries({ queryKey: committeeKey }),
        client.invalidateQueries({ queryKey: ["platform", "new-products"] }),
        client.invalidateQueries({ queryKey: ["platform", "myday"] }),
      ]);
      success?.(data);
    },
  });
}

export function SaveStatus({
  mutation,
}: {
  mutation: { isPending: boolean; isSuccess?: boolean; error: Error | null };
}) {
  if (mutation.isPending)
    return <AiProgress phase="running" label={t.saving} compact />;
  if (mutation.error) return <p role="alert">{mutation.error.message}</p>;
  if (mutation.isSuccess) return <p role="status">{t.saved}</p>;
  return null;
}

export function MutatingForm({
  children,
  submit,
  text = t.save,
  pending,
  disabled = false,
  secondary,
}: {
  children?: ReactNode;
  submit: () => void;
  text?: string;
  pending: boolean;
  disabled?: boolean;
  secondary?: ReactNode;
}) {
  function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!pending && !disabled) submit();
  }
  return (
    <form className="ak12-form" onSubmit={save}>
      {children}
      <ButtonGroup>
        <Button type="submit" variant="primary" disabled={pending || disabled}>
          {text}
        </Button>
        {secondary}
      </ButtonGroup>
    </form>
  );
}

export function ScheduleForm({
  zone,
  initial,
  submit,
  pending,
  text,
}: {
  zone: string;
  initial: string;
  submit: (iso: string) => void;
  pending: boolean;
  text: string;
}) {
  const [at, setAt] = useState(localDate(initial, zone));
  return (
    <MutatingForm
      pending={pending}
      text={text}
      submit={() => submit(inputInstant(at, zone))}
    >
      <Input
        label={`${t.meetingTime} · ${zone}`}
        type="datetime-local"
        value={at}
        required
        onChange={(event) => setAt(event.target.value)}
      />
    </MutatingForm>
  );
}
