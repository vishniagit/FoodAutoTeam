import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../../api/client";
import { moneyWithoutKopecks } from "../../lib/format";
import { result } from "../../shell/model";
import { Failure, Table } from "../../ui/Operations";
import { Dialog } from "../../ui/overlays";
import { Button, Checkbox, Input, Select } from "../../ui/primitives";
import { copySiteValue, IPField } from "./SiteAccess";
import {
  feedAddress,
  feedFormats,
  shopCurl,
  type VerificationFormat,
} from "./shop-model";
import {
  keys,
  shopScopes,
  splitIPs,
  type ClientInput,
  type SiteOptions,
} from "./site-model";

type Mode = "feed" | "server";
const modes = [
  { value: "feed", label: "Магазин забирает файл по ссылке (YML или CSV)" },
  { value: "server", label: "Разработчик подключает API" },
];

export function ShopWizard({
  options,
  close,
}: {
  options: SiteOptions;
  close: () => void;
}) {
  const [mode, setMode] = useState<Mode>("feed");
  const [step, setStep] = useState(1);
  const [name, setName] = useState("Интернет-магазин");
  const [ips, setIPs] = useState("");
  const [scopes, setScopes] = useState<ClientInput["scopes"]>([...shopScopes]);
  const [format, setFormat] = useState<VerificationFormat>("catalog.yml");
  const cache = useQueryClient();
  const create = useMutation({
    gcTime: 0,
    mutationFn: () =>
      result(
        api.POST("/v3/settings/site/clients", {
          body: {
            name: name.trim(),
            kind: mode,
            scopes,
            allowed_ips: splitIPs(ips),
            rate_per_minute: options.rates[mode],
          },
        }),
      ),
    onSuccess: (value) => {
      setFormat(
        mode === "server"
          ? "nomenclature"
          : value.client.scopes.includes("nomenclature")
            ? "catalog.yml"
            : "stock.csv",
      );
      setStep(3);
      void cache.invalidateQueries({ queryKey: [...keys, "clients"] });
    },
  });
  const check = useMutation({
    gcTime: 0,
    mutationFn: (key: string) =>
      result(
        api.POST("/v3/settings/site/clients/check", { body: { key, format } }),
      ),
  });
  const issued = create.data;
  const formats = Object.entries(feedFormats).filter(([value]) =>
    issued?.client.scopes.includes(
      value === "stock.csv" ? "fulfillment" : "nomenclature",
    ),
  );
  return (
    <Dialog
      open
      title="Подключить магазин"
      description={`Шаг ${step} из 3`}
      onOpenChange={(open) => !open && close()}
    >
      {step === 1 && (
        <div className="stack">
          <Select
            label="Способ подключения"
            options={modes}
            value={mode}
            onChange={(value) =>
              setMode(value === "server" ? "server" : "feed")
            }
          />
          <Button variant="primary" onClick={() => setStep(2)}>
            Продолжить
          </Button>
        </div>
      )}
      {step === 2 && (
        <form
          className="stack"
          onSubmit={(event) => {
            event.preventDefault();
            create.mutate();
          }}
        >
          <Input
            label="Название ключа"
            required
            maxLength={120}
            value={name}
            onChange={(event) => setName(event.target.value)}
          />
          <fieldset className="site-fieldset">
            <legend>Разделы</legend>
            {shopScopes.map((scope) => (
              <Checkbox
                key={scope}
                label={options.scopes[scope]}
                showLabel
                checked={scopes.includes(scope)}
                disabled={scope === "nomenclature"}
                onChange={(checked) =>
                  setScopes(
                    checked
                      ? [...scopes, scope]
                      : scopes.filter((s) => s !== scope),
                  )
                }
              />
            ))}
          </fieldset>
          <IPField value={ips} onChange={setIPs} />
          <Failure error={create.error} />
          <div className="site-actions">
            <Button onClick={() => setStep(1)} disabled={create.isPending}>
              Назад
            </Button>
            <Button
              variant="primary"
              type="submit"
              busy={create.isPending}
              disabled={!name.trim()}
            >
              Создать ключ
            </Button>
          </div>
        </form>
      )}
      {step === 3 && issued && (
        <div className="stack">
          <p>
            Скопируйте реквизиты подключения. Полное значение ключа показано
            один раз.
          </p>
          {mode === "feed" ? (
            formats.map(([value, label]) => {
              const link = feedAddress(
                window.location.origin,
                value as keyof typeof feedFormats,
                issued.key,
              );
              return (
                <div className="shop-share-row" key={value}>
                  <Input label={label} readOnly value={link} />
                  <Button
                    aria-label={`Скопировать · ${label}`}
                    onClick={() => void copySiteValue(link)}
                  >
                    Скопировать
                  </Button>
                </div>
              );
            })
          ) : (
            <div className="shop-share-row">
              <Input
                label="Запрос curl"
                readOnly
                value={shopCurl(window.location.origin, issued.key)}
              />
              <Button
                onClick={() =>
                  void copySiteValue(
                    shopCurl(window.location.origin, issued.key),
                  )
                }
              >
                Скопировать
              </Button>
            </div>
          )}
          {mode === "feed" && (
            <Select
              label="Файл для проверки"
              value={format}
              options={formats.map(([value, label]) => ({ value, label }))}
              onChange={(value) => {
                if (value in feedFormats)
                  setFormat(value as VerificationFormat);
                check.reset();
              }}
            />
          )}
          {issued.client.allowed_ips.length > 0 && (
            <p className="muted">
              При проверке используется IP текущего подключения к платформе.
              Адрес магазина проверьте с его сервера.
            </p>
          )}
          <Button
            variant="primary"
            busy={check.isPending}
            onClick={() => check.mutate(issued.key)}
          >
            Проверить
          </Button>
          <Failure error={check.error} />
          {check.data?.error && <p role="alert">{check.data.error}</p>}
          {check.data && !check.data.error && (
            <>
              <p role="status">
                Строк в результате: {check.data.count}. Показаны первые 20.
              </p>
              {!!check.data.rows?.length && (
                <div className="shop-preview">
                  <Table
                    label="Предпросмотр выгрузки"
                    headings={["Код", "Название", "Цена", "Остаток"]}
                    numericHeadings={["Цена", "Остаток"]}
                  >
                    {check.data.rows.map((row) => (
                      <tr key={row.code}>
                        <th scope="row">{row.code}</th>
                        <td>{row.name ?? "—"}</td>
                        <td className="numeric">
                          {row.price == null
                            ? "—"
                            : moneyWithoutKopecks(row.price)}
                        </td>
                        <td className="numeric">{row.quantity ?? "—"}</td>
                      </tr>
                    ))}
                  </Table>
                </div>
              )}
            </>
          )}
        </div>
      )}
    </Dialog>
  );
}
