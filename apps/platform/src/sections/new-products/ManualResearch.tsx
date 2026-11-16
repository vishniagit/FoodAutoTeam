import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { api } from "../../api/client";
import type { components } from "../../api/schema";
import { Input, Button } from "../../ui/primitives";
import { Failure } from "../../ui/Operations";
import { result } from "./request";
import { n11 as t } from "../../i18n/n11";
export default function ManualResearch({
  brief,
  done,
}: {
  brief: components["schemas"]["Brief"];
  done: (id: string) => Promise<void>;
}) {
  const [name, setName] = useState(""),
    [url, setUrl] = useState(""),
    [excerpt, setExcerpt] = useState(""),
    [requestKey, setRequestKey] = useState(() => crypto.randomUUID());
  const save = useMutation({
    mutationFn: () =>
      result(
        api.POST("/v3/new-products/discovery/manual", {
          body: {
            brief: {
              ...brief,
              query: brief.query.trim().length >= 5 ? brief.query : name,
            },
            name,
            url,
            excerpt,
            request_key: requestKey,
          },
        }),
      ),
    onSuccess: (r) => done(String(r.id)),
  });
  return (
    <form
      className="stack"
      onSubmit={(e) => {
        e.preventDefault();
        save.mutate();
      }}
    >
      <Input
        label={t.sourceName}
        value={name}
        minLength={5}
        maxLength={200}
        required
        onChange={(e) => {
          setName(e.target.value);
          setRequestKey(crypto.randomUUID());
        }}
      />
      <Input
        label={t.sourceUrl}
        type="url"
        value={url}
        maxLength={2000}
        required
        onChange={(e) => {
          setUrl(e.target.value);
          setRequestKey(crypto.randomUUID());
        }}
      />
      <Input
        label={t.excerpt}
        value={excerpt}
        minLength={10}
        maxLength={1400}
        required
        onChange={(e) => {
          setExcerpt(e.target.value);
          setRequestKey(crypto.randomUUID());
        }}
      />
      <Failure error={save.error} />
      <Button disabled={save.isPending}>{t.addSource}</Button>
    </form>
  );
}
