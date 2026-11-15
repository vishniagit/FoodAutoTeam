import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../api/client";
import type { Me } from "../../shell/model";
import { result } from "./request";
import { Button, Card, Input, Select } from "../../ui/primitives";
import { State, Failure, Value } from "../../ui/Operations";
import PeriodPicker from "../../ui/PeriodPicker";
import { p22 as t } from "../../i18n/p22";
import { rows, record, str, safeLink, dateValue, type Row } from "./model";
import { key } from "./forms";
export default function Competitors({ me }: { me: Me }) {
  const client = useQueryClient(),
    [adding, setAdding] = useState(false);
  const query = useQuery({
    queryKey: [...key, "competition"],
    queryFn: () => result(api.GET("/v3/new-products/competition")),
  });
  const refresh = async () => {
    await client.invalidateQueries({ queryKey: [...key, "competition"] });
  };
  return (
    <Card title={t.competitors}>
      <State query={query} />
      {me.permissions.includes("sales.write") && (
        <Button onClick={() => setAdding((v) => !v)}>{t.addWatch}</Button>
      )}
      {adding && (
        <WatchForm
          offers={rows(query.data?.items)}
          done={async () => {
            setAdding(false);
            await refresh();
          }}
        />
      )}
      {!rows(query.data?.items).some((row) => rows(row.watches).length) && (
        <p className="muted">{t.noCompetitors}</p>
      )}
      {rows(query.data?.items)
        .filter((offer) => rows(offer.watches).length > 0)
        .map((offer) => (
          <div className="np-record" key={str(offer.offer_id)}>
            <h3>
              {str(offer.name)} · {str(offer.provider).toUpperCase()}
            </h3>
            {rows(offer.watches).map((w) => (
              <Watch
                key={str(w.id) + ":" + str(w.version)}
                watch={w}
                write={Boolean(query.data?.can_write)}
                done={refresh}
              />
            ))}
          </div>
        ))}
    </Card>
  );
}
function WatchForm({
  offers,
  done,
}: {
  offers: Row[];
  done: () => Promise<void>;
}) {
  const [offer, setOffer] = useState(""),
    [provider, setProvider] = useState("wb"),
    [seller, setSeller] = useState(""),
    [url, setUrl] = useState(""),
    [region, setRegion] = useState(""),
    [unit, setUnit] = useState("piece"),
    [own, setOwn] = useState(""),
    [rival, setRival] = useState("");
  const mutation = useMutation({
    mutationFn: () =>
      result(
        api.POST("/v3/new-products/competition/watches", {
          body: {
            offer_id: offer,
            provider: provider as "wb" | "ozon" | "ym",
            seller,
            url,
            region,
            unit: unit as "kg" | "l" | "piece",
            own_quantity: own,
            rival_quantity: rival,
          },
        }),
      ),
    onSuccess: done,
  });
  return (
    <form
      className="stack"
      onSubmit={(e) => {
        e.preventDefault();
        mutation.mutate();
      }}
    >
      <Select
        label={t.offer}
        value={offer}
        onChange={setOffer}
        options={[
          { value: "", label: t.offer },
          ...offers.map((o) => ({
            value: str(o.offer_id),
            label: str(o.name) + " · " + str(o.provider),
          })),
        ]}
      />
      <Select
        label={t.provider}
        value={provider}
        onChange={setProvider}
        options={["wb", "ozon", "ym"].map((value) => ({
          value,
          label: value.toUpperCase(),
        }))}
      />
      <Input
        label={t.seller}
        required
        maxLength={200}
        value={seller}
        onChange={(e) => setSeller(e.target.value)}
      />
      <Input
        label={t.url}
        type="url"
        required
        maxLength={1500}
        value={url}
        onChange={(e) => setUrl(e.target.value)}
      />
      <Input
        label={t.region}
        required
        maxLength={120}
        value={region}
        onChange={(e) => setRegion(e.target.value)}
      />
      <Select
        label={t.unit}
        value={unit}
        onChange={setUnit}
        options={[
          { value: "piece", label: "шт." },
          { value: "kg", label: "кг" },
          { value: "l", label: "л" },
        ]}
      />
      <Input
        label={t.ownQuantity}
        type="number"
        required
        min="0.0001"
        step="0.0001"
        value={own}
        onChange={(e) => setOwn(e.target.value)}
      />
      <Input
        label={t.rivalQuantity}
        type="number"
        required
        min="0.0001"
        step="0.0001"
        value={rival}
        onChange={(e) => setRival(e.target.value)}
      />
      <Failure error={mutation.error} />
      <Button disabled={mutation.isPending || !offer}>{t.save}</Button>
    </form>
  );
}
function Watch({
  watch: w,
  write,
  done,
}: {
  watch: Row;
  write: boolean;
  done: () => Promise<void>;
}) {
  const [adding, setAdding] = useState(false),
    [price, setPrice] = useState(""),
    [day, setDay] = useState(new Date().toISOString().slice(0, 10)),
    [requestKey] = useState(() => crypto.randomUUID()),
    [showHistory, setShowHistory] = useState(false);
  const toggle = useMutation({
    mutationFn: () =>
      result(
        api.PATCH("/v3/new-products/competition/watches/{identity}", {
          params: { path: { identity: str(w.id) } },
          body: { version: Number(w.version), enabled: !w.enabled },
        }),
      ),
    onSuccess: done,
  });
  const history = useQuery({
    queryKey: [...key, "competition", "history", w.id],
    enabled: showHistory,
    queryFn: () =>
      result(
        api.GET("/v3/new-products/competition/watches/{identity}/history", {
          params: { path: { identity: str(w.id) } },
        }),
      ),
  });
  const observe = useMutation({
    mutationFn: () =>
      result(
        api.POST(
          "/v3/new-products/competition/watches/{identity}/observations",
          {
            params: { path: { identity: str(w.id) } },
            body: {
              request_key: requestKey,
              observed_at: day + "T12:00:00+03:00",
              price,
              condition: "regular",
              note: "",
            },
          },
        ),
      ),
    onSuccess: async () => {
      setAdding(false);
      await history.refetch();
      await done();
    },
  });
  return (
    <article className="np-record">
      <strong>
        {str(w.seller)} · {str(w.region)}
      </strong>
      {safeLink(w.url) && (
        <a href={safeLink(w.url)} target="_blank" rel="noreferrer">
          {t.sources}
        </a>
      )}
      <span>
        <Value value={record(w.latest).price} currency /> ·{" "}
        {dateValue(record(w.latest).observed_at)}
      </span>
      {write && (
        <div className="row np-wrap">
          <Button disabled={toggle.isPending} onClick={() => toggle.mutate()}>
            {w.enabled ? t.disable : t.enable}
          </Button>
          <Button onClick={() => setAdding((v) => !v)}>{t.observe}</Button>
        </div>
      )}
      <Button onClick={() => setShowHistory((v) => !v)}>{t.history}</Button>
      <Failure error={toggle.error} />
      {showHistory && (
        <>
          <State query={history} />
          {rows(history.data?.items).map((row) => (
            <p key={str(row.id)}>
              {dateValue(row.observed_at)} ·{" "}
              <Value value={row.price} currency />
            </p>
          ))}
        </>
      )}
      {adding && (
        <form
          className="stack"
          onSubmit={(e) => {
            e.preventDefault();
            observe.mutate();
          }}
        >
          <Input
            label={t.observedPrice}
            type="number"
            min="0.01"
            step="0.01"
            required
            value={price}
            onChange={(e) => setPrice(e.target.value)}
          />
          <PeriodPicker
            label={t.observedAt}
            mode="date"
            value={day}
            onChange={setDay}
            required
          />
          <Failure error={observe.error} />
          <Button disabled={observe.isPending}>{t.save}</Button>
        </form>
      )}
    </article>
  );
}
