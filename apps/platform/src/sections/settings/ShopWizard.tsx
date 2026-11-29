import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../../api/client";
import { moneyWithoutKopecks } from "../../lib/format";
import { result } from "../../shell/model";
import { Failure, Table } from "../../ui/Operations";
import { Dialog } from "../../ui/overlays";
import { Button, Input, Select } from "../../ui/primitives";
import { copySiteValue, IPField } from "./SiteAccess";
import { HandoverActions } from "./ShopHandover";
import { ShopProfileForm, useProfileOptions } from "./ShopProfileForm";
import {
  feedAddress,
  feedFormats,
  handoverNotice,
  initialProfile,
  profileScopes,
  shopCurl,
  type ShopProfile,
  type VerificationFormat,
} from "./shop-model";
import { keys, splitIPs, type SiteOptions } from "./site-model";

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
  const [rate, setRate] = useState<number | null>(null);
  const [expires, setExpires] = useState("");
  const [draft, setDraft] = useState<ShopProfile>();
  const [format, setFormat] = useState<VerificationFormat>("catalog.yml");
  const settings = useProfileOptions();
  const profile = draft ?? (settings.data && initialProfile(settings.data));
  const cache = useQueryClient();
  const create = useMutation({
    gcTime: 0,
    mutationFn: () => {
      if (!profile || !settings.data)
        throw new Error("Состав данных не загружен");
      return result(
        api.POST("/v3/settings/site/clients", {
          body: {
            name: name.trim(),
            kind: mode,
            purpose: "shop",
            scopes: profileScopes(settings.data, profile),
            profile,
            allowed_ips: splitIPs(ips),
            rate_per_minute: rate ?? options.rates[mode],
            expires_at: expires ? expires + "T00:00:00Z" : null,
          },
        }),
      );
    },
    onSuccess: ({ client }) => {
      const catalog = client.scopes.includes("nomenclature");
      setFormat(
        mode === "server"
          ? catalog
            ? "nomenclature"
            : "fulfillment"
          : catalog
            ? "catalog.yml"
            : "stock.csv",
      );
      setStep(4);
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
  const rows = check.data?.rows ?? [];
  const columns = (
    [
      ["code", "Код"],
      ["name", "Название"],
      ["price", "Цена"],
      ["quantity", "Остаток"],
    ] as const
  ).filter(([field]) => rows.some((row) => field in row));
  return (
    <Dialog
      open
      title="Подключить магазин"
      description={`Шаг ${step} из 4 · ${["Способ подключения", "Состав данных", "Ограничения", "Готово"][step - 1]}`}
      onOpenChange={(open) => !open && close()}
    >
      {step === 1 && (
        <form
          className="stack"
          onSubmit={(event) => {
            event.preventDefault();
            setStep(2);
          }}
        >
          <Input
            label="Название ключа"
            required
            maxLength={120}
            value={name}
            onChange={(event) => setName(event.target.value)}
          />
          <Select
            label="Способ подключения"
            options={modes}
            value={mode}
            onChange={(value) =>
              setMode(value === "server" ? "server" : "feed")
            }
          />
          <Button variant="primary" type="submit" disabled={!name.trim()}>
            Продолжить
          </Button>
        </form>
      )}
      {step === 2 && (
        <form
          className="stack"
          onSubmit={(event) => {
            event.preventDefault();
            setStep(3);
          }}
        >
          {settings.isPending && (
            <p role="status">Загружаем настройки состава…</p>
          )}
          <Failure error={settings.error} />
          {settings.data && profile && (
            <ShopProfileForm
              options={settings.data}
              profile={profile}
              onChange={setDraft}
              mode={mode}
            />
          )}
          <div className="site-actions">
            <Button type="button" onClick={() => setStep(1)}>
              Назад
            </Button>
            <Button variant="primary" type="submit" disabled={!profile}>
              Продолжить
            </Button>
          </div>
        </form>
      )}
      {step === 3 && (
        <form
          className="stack"
          onSubmit={(event) => {
            event.preventDefault();
            create.mutate();
          }}
        >
          <IPField value={ips} onChange={setIPs} />
          <Input
            label="Запросов в минуту"
            type="number"
            min={1}
            max={1200}
            required
            value={rate ?? options.rates[mode]}
            onChange={(event) => setRate(event.target.valueAsNumber)}
          />
          <Input
            label="Дата отзыва по сроку (UTC)"
            type="date"
            value={expires}
            onChange={(event) => setExpires(event.target.value)}
          />
          <Failure error={create.error} />
          <div className="site-actions">
            <Button
              type="button"
              onClick={() => setStep(2)}
              disabled={create.isPending}
            >
              Назад
            </Button>
            <Button variant="primary" type="submit" busy={create.isPending}>
              Создать ключ
            </Button>
          </div>
        </form>
      )}
      {step === 4 && issued && (
        <div className="stack">
          <p>Полное значение ключа показано один раз.</p>
          <p>{handoverNotice}.</p>
          <div className="shop-share-row">
            <Input label="Новый ключ" readOnly value={issued.key} />
            <Button onClick={() => void copySiteValue(issued.key)}>
              Скопировать ключ
            </Button>
          </div>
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
                value={shopCurl(
                  window.location.origin,
                  issued.key,
                  format === "fulfillment",
                )}
              />
              <Button
                onClick={() =>
                  void copySiteValue(
                    shopCurl(
                      window.location.origin,
                      issued.key,
                      format === "fulfillment",
                    ),
                  )
                }
              >
                Скопировать
              </Button>
            </div>
          )}
          <HandoverActions identity={issued.client.id} issuedKey={issued.key} />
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
            busy={check.isPending}
            onClick={() => check.mutate(issued.key)}
          >
            Проверить
          </Button>
          <Failure error={check.error} />
          {check.data?.error && <p role="alert">{check.data.error}</p>}
          {check.data && !check.data.error && (
            <>
              <p role="status">Строк в результате · {check.data.count}.</p>
              {rows.length > 0 && (
                <div className="shop-preview">
                  <Table
                    label="Результат проверки ключа"
                    headings={columns.map(([, label]) => label)}
                    numericHeadings={["Цена", "Остаток"]}
                  >
                    {rows.map((row) => (
                      <tr key={row.code}>
                        {columns.map(([field]) => {
                          if (field === "code")
                            return (
                              <th scope="row" key={field}>
                                {row.code}
                              </th>
                            );
                          const value = row[field];
                          return (
                            <td
                              key={field}
                              className={field === "name" ? "" : "numeric"}
                            >
                              {field === "price" && typeof value === "number"
                                ? moneyWithoutKopecks(value)
                                : (value ?? "—")}
                            </td>
                          );
                        })}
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
