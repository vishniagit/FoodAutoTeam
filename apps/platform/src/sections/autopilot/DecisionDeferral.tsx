import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "../../api/client";
import { Dialog } from "../../ui/overlays";
import { Failure } from "../../ui/Operations";
import { Button, Input, Select } from "../../ui/primitives";
import { addDays, todayMoscow } from "../tasks/quick-parser";
import { t } from "./copy";
import { decisionResult } from "./decision-result";
import { queryKey, type Action } from "./model";

export function DecisionDeferral({ item }: { item: Action }) {
  const client = useQueryClient();
  const [open, setOpen] = useState(false);
  const [preset, setPreset] = useState("1");
  const [date, setDate] = useState("");
  const [reason, setReason] = useState("");
  const today = todayMoscow();
  const until = preset === "date" ? date : addDays(today, Number(preset));
  const params = { path: { identity: item.id } };
  const mutation = useMutation({
    mutationFn: () =>
      item.status === "deferred"
        ? decisionResult(
            api.POST("/v3/autopilot/decisions/{identity}/return", {
              params,
              body: { version: item.version },
            }),
          )
        : decisionResult(
            api.POST("/v3/autopilot/decisions/{identity}/defer", {
              params,
              body: { version: item.version, until, reason },
            }),
          ),
    onSuccess: async () => {
      setOpen(false);
      await Promise.all([
        client.invalidateQueries({ queryKey }),
        client.invalidateQueries({ queryKey: ["platform", "actions"] }),
        client.invalidateQueries({ queryKey: ["platform", "myday"] }),
      ]);
    },
  });
  if (item.status !== "draft" && item.status !== "deferred") return null;
  return (
    <>
      {item.status === "deferred" ? (
        <Button disabled={mutation.isPending} onClick={() => mutation.mutate()}>
          {t.returnNow}
        </Button>
      ) : (
        <Button
          onClick={() => {
            setPreset("1");
            setDate("");
            setReason("");
            mutation.reset();
            setOpen(true);
          }}
        >
          {t.defer}
        </Button>
      )}
      {!open && <Failure error={mutation.error} />}
      <Dialog
        open={open}
        onOpenChange={setOpen}
        title={t.deferTitle}
        description={t.deferHint}
      >
        <form
          className="stack"
          onSubmit={(event) => {
            event.preventDefault();
            if (until > today) mutation.mutate();
          }}
        >
          <Select
            label={t.deferPeriod}
            value={preset}
            onChange={setPreset}
            options={t.deferOptions.map(([value, label]) => ({ value, label }))}
          />
          {preset === "date" && (
            <Input
              type="date"
              label={t.deferDate}
              hint={t.deferDateHelp}
              min={addDays(today, 1)}
              value={date}
              onChange={(event) => setDate(event.target.value)}
              required
            />
          )}
          <Input
            label={t.deferReason}
            hint={t.deferReasonHelp}
            value={reason}
            maxLength={2000}
            onChange={(event) => setReason(event.target.value)}
          />
          <Failure error={mutation.error} />
          <Button
            type="submit"
            variant="primary"
            disabled={until <= today || mutation.isPending}
          >
            {t.defer}
          </Button>
        </form>
      </Dialog>
    </>
  );
}
