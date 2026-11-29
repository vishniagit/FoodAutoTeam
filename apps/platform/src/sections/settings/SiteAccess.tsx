import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { toast } from "sonner";
import { api } from "../../api/client";
import { result } from "../../shell/model";
import { Dialog, Menu } from "../../ui/overlays";
import {
  Button,
  Card,
  Checkbox,
  Input,
  Select,
  Textarea,
} from "../../ui/primitives";
import { DateValue, Failure, Table } from "../../ui/Operations";
import { HandoverActions } from "./ShopHandover";
import { ShopProfileEditor } from "./ShopProfileForm";
import { ShopWizard } from "./ShopWizard";
import { feedFormats, type VerificationFormat } from "./shop-model";
import {
  browserKey,
  allowsScope,
  clientDraft,
  keys,
  shopScopes,
  tildaBlock,
  splitIPs,
  type ClientInput,
  type SiteClient,
  type SiteOptions,
} from "./site-model";

export const keyTypes = {
  browser: "Для сайта (виден в коде страницы)",
  server: "Для своего сервера (секретный)",
  feed: "Для выгрузки по ссылке (фид)",
};
const purposes = {
  site: "Сайт",
  shop: "Интернет-магазин",
  server: "Свой сервер",
};

function hasShopData(row: SiteClient) {
  return (
    row.kind !== "browser" &&
    (row.scopes.includes("nomenclature") || row.scopes.includes("fulfillment"))
  );
}

const toDate = (value: string | null | undefined) =>
  value ? value.slice(0, 10) : "";

export async function copySiteValue(value: string) {
  try {
    await navigator.clipboard.writeText(value);
    toast.success("Скопировано");
  } catch {
    toast.error("Скопируйте текст вручную");
  }
}

export function SiteAccess({
  options,
  writable,
}: {
  options: SiteOptions;
  writable: boolean;
}) {
  const query = useQuery({
    queryKey: [...keys, "clients"],
    queryFn: () => result(api.GET("/v3/settings/site/clients")),
  });
  const [editor, setEditor] = useState<SiteClient | "new" | null>(null);
  const [revoke, setRevoke] = useState<SiteClient | null>(null);
  const [issued, setIssued] = useState<{
    key: string;
    kind: ClientInput["kind"];
  } | null>(null);
  const [profile, setProfile] = useState<SiteClient | null>(null);
  const [handover, setHandover] = useState<SiteClient | null>(null);
  const [wizard, setWizard] = useState(false);
  const [check, setCheck] = useState(false);
  const [block, setBlock] = useState(false);
  const client = useQueryClient();
  const revokeKey = useMutation({
    mutationFn: (row: SiteClient) =>
      result(
        api.POST("/v3/settings/site/clients/{identity}/revoke", {
          params: { path: { identity: row.id } },
          body: { version: row.version },
        }),
      ),
    onSuccess: async () => {
      setRevoke(null);
      await client.invalidateQueries({ queryKey: [...keys, "clients"] });
    },
  });
  return (
    <>
      <Card
        title="Ключи доступа"
        className="site-key-table"
        aside={
          <div className="site-actions">
            <Button onClick={() => setCheck(true)}>Проверить</Button>
            {writable && (
              <Button variant="primary" onClick={() => setEditor("new")}>
                Создать ключ
              </Button>
            )}
          </div>
        }
      >
        {query.isPending && (
          <p role="status" aria-busy="true">
            Загружаем ключи…
          </p>
        )}
        {query.error && <Failure error={query.error} />}
        {query.data?.length === 0 && (
          <p className="muted">
            Ключей пока нет. Создайте ключ для сайта, сервера или фида.
          </p>
        )}
        {!!query.data?.length && (
          <Table
            label="Ключи доступа"
            numericHeadings={["Лимит в минуту"]}
            headings={[
              "Название и тип",
              "Назначение",
              "Состав данных",
              "Разделы",
              "Разрешённые сайты или IP",
              "Лимит в минуту",
              "Даты",
              "За 7 дней",
              "Действия",
            ]}
          >
            {query.data.map((row) => (
              <tr key={row.id}>
                <th scope="row">
                  {row.name}
                  <div className="muted">
                    {keyTypes[row.kind]} · {row.key_prefix}…
                  </div>
                  {row.revoked_at ? (
                    <span>Отозван</span>
                  ) : (
                    row.expires_at && (
                      <span>
                        Срок до <DateValue value={row.expires_at} />
                      </span>
                    )
                  )}
                </th>
                <td>{purposes[row.purpose]}</td>
                <td>{row.profile_label ?? "По разделам"}</td>
                <td>
                  {row.scopes.map((scope) => options.scopes[scope]).join(", ")}
                </td>
                <td>
                  {(row.kind === "browser"
                    ? row.origins
                    : row.allowed_ips
                  ).join(", ") || "—"}
                </td>
                <td className="numeric">{row.rate_per_minute}</td>
                <td>
                  <div className="site-key-dates">
                    <span>
                      Создан <DateValue value={row.created_at} />
                    </span>
                    <span>
                      {row.last_used_at ? (
                        <>
                          Последний запрос{" "}
                          <DateValue value={row.last_used_at} time />
                        </>
                      ) : (
                        "Запросов ещё не было"
                      )}
                    </span>
                  </div>
                </td>
                <td>
                  <div className="site-key-dates">
                    <span>Запросы · {row.requests ?? 0}</span>
                    <span>Ошибки · {row.errors ?? 0}</span>
                  </div>
                </td>
                <td>
                  {!row.revoked_at && (writable || hasShopData(row)) && (
                    <Menu
                      modal={false}
                      trigger={
                        <Button
                          size="compact"
                          aria-label={`Действия · ${row.name}`}
                        >
                          Действия
                        </Button>
                      }
                      items={[
                        ...(writable
                          ? [
                              {
                                label: "Изменить",
                                action: () => setEditor(row),
                              },
                              ...(hasShopData(row)
                                ? [
                                    {
                                      label: "Состав данных",
                                      action: () => setProfile(row),
                                    },
                                  ]
                                : []),
                            ]
                          : []),
                        ...(hasShopData(row)
                          ? [
                              {
                                label: "Инструкция для магазина",
                                action: () => setHandover(row),
                              },
                            ]
                          : []),
                        ...(writable
                          ? [
                              {
                                label: "Отозвать",
                                action: () => {
                                  revokeKey.reset();
                                  setRevoke(row);
                                },
                              },
                            ]
                          : []),
                      ]}
                    />
                  )}
                </td>
              </tr>
            ))}
          </Table>
        )}
      </Card>
      <Card
        title="Документация и подключение"
        aside={<Button onClick={() => setBlock(true)}>Блок для Tilda</Button>}
      >
        <ol className="site-steps">
          <li>
            Создайте ключ для сайта и добавьте адрес сайта и предпросмотра
            Tilda.
          </li>
          <li>Опубликуйте товары в разделе «Товары на сайте».</li>
          <li>
            Скопируйте готовый блок с ключом и вставьте его в T123 в Tilda.
          </li>
          <li>
            Проверьте каталог в предпросмотре Tilda и на опубликованном сайте.
          </li>
        </ol>
        <Table label="Маршруты API" headings={["Маршрут", "Данные"]}>
          {Object.entries({
            products: "Товары, поиск, категории, метки и фильтр по площадке",
            "products/{slug}": "Один товар",
            categories: "Категории с числом товаров",
            reviews: "Отзывы по товару или площадке",
            meta: "Бренд, ссылки и число товаров",
          }).map(([path, label]) => (
            <tr key={path}>
              <th scope="row">
                <code>/public/v1/{path}</code>
              </th>
              <td>{label}</td>
            </tr>
          ))}
        </Table>
        <code className="site-code">{`curl -H 'X-Api-Key: ВАШ_КЛЮЧ' '${location.origin}/public/v1/products?limit=10'`}</code>
        <a href="/public/v1/openapi.json" target="_blank" rel="noreferrer">
          Контракт OpenAPI
        </a>
      </Card>
      {editor && (
        <ClientEditor
          options={options}
          row={editor === "new" ? undefined : editor}
          close={() => setEditor(null)}
          shop={() => {
            setEditor(null);
            setWizard(true);
          }}
          issued={(value) => {
            setEditor(null);
            setIssued(value);
          }}
        />
      )}
      {wizard && (
        <ShopWizard options={options} close={() => setWizard(false)} />
      )}
      {profile && (
        <ShopProfileEditor
          row={profile}
          options={options}
          close={() => setProfile(null)}
        />
      )}
      {handover && (
        <Dialog
          open
          title="Инструкция для магазина"
          description="Ключ выдан при создании. Если он потерян, создайте новый ключ."
          onOpenChange={(value) => !value && setHandover(null)}
        >
          <HandoverActions identity={handover.id} />
        </Dialog>
      )}
      {issued && (
        <Dialog
          open
          onOpenChange={(v) => !v && setIssued(null)}
          title="Ключ создан"
          description="Скопируйте ключ — больше он показан не будет."
        >
          <div className="stack">
            <Input label="Новый ключ" value={issued.key} readOnly />
            <div className="site-actions">
              <Button onClick={() => void copySiteValue(issued.key)}>
                Скопировать ключ
              </Button>
              {issued.kind === "browser" && (
                <Button variant="primary" onClick={() => setBlock(true)}>
                  Блок для Tilda
                </Button>
              )}
            </div>
          </div>
        </Dialog>
      )}
      {revoke && (
        <Dialog
          open
          onOpenChange={(v) => !v && setRevoke(null)}
          title="Отозвать ключ"
          description={`Запросы с ключом «${revoke.name}» перестанут работать. Для подключения понадобится новый ключ.`}
        >
          <div className="stack">
            {revokeKey.error && <Failure error={revokeKey.error} />}
            <Button
              variant="danger"
              busy={revokeKey.isPending}
              onClick={() => revokeKey.mutate(revoke)}
            >
              Отозвать ключ
            </Button>
          </div>
        </Dialog>
      )}
      {check && <CheckKey close={() => setCheck(false)} />}
      {block && (
        <Tilda
          initial={issued?.kind === "browser" ? issued.key : ""}
          close={() => setBlock(false)}
        />
      )}
    </>
  );
}

function ClientEditor({
  options,
  row,
  close,
  shop,
  issued,
}: {
  options: SiteOptions;
  row?: SiteClient;
  close: () => void;
  shop: () => void;
  issued: (value: { key: string; kind: ClientInput["kind"] }) => void;
}) {
  const client = useQueryClient();
  const [draft, setDraft] = useState(() =>
    clientDraft(options, row?.kind ?? "browser", row),
  );
  const [originLines, setOriginLines] = useState(
    draft.origins?.join("\n") ?? "",
  );
  const [ipLines, setIPLines] = useState(draft.allowed_ips?.join("\n") ?? "");
  const save = useMutation({
    gcTime: 0,
    mutationFn: async (input: ClientInput) => {
      if (row) {
        await result(
          api.PUT("/v3/settings/site/clients/{identity}", {
            params: { path: { identity: row.id } },
            body: { ...input, version: row.version },
          }),
        );
        close();
      } else {
        const value = await result(
          api.POST("/v3/settings/site/clients", { body: input }),
        );
        issued({ key: value.key, kind: value.client.kind });
      }
      await client.invalidateQueries({ queryKey: [...keys, "clients"] });
    },
  });
  return (
    <Dialog
      open
      onOpenChange={(v) => !v && close()}
      title={row ? "Изменить ключ" : "Создать ключ"}
      description="Выберите разделы данных и задайте лимит запросов."
    >
      <form
        className="stack"
        onSubmit={(event) => {
          event.preventDefault();
          save.mutate({
            ...draft,
            allowed_ips: draft.kind === "browser" ? [] : splitIPs(ipLines),
            origins:
              draft.kind === "browser"
                ? originLines.split(/\s+/).filter(Boolean)
                : [],
          });
        }}
      >
        <Input
          label="Название ключа"
          required
          maxLength={120}
          value={draft.name}
          onChange={(e) => setDraft({ ...draft, name: e.target.value })}
        />
        {!row && (
          <Select
            label="Тип ключа"
            value={draft.kind}
            options={Object.entries(keyTypes).map(([value, label]) => ({
              value,
              label,
            }))}
            onChange={(value) => {
              if (value === "feed") {
                shop();
                return;
              }
              if (value !== "browser" && value !== "server") return;
              const next = clientDraft(options, value);
              setDraft({
                ...next,
                name: draft.name,
                expires_at: draft.expires_at,
              });
              setOriginLines(next.origins?.join("\n") ?? "");
            }}
          />
        )}
        <fieldset className="site-fieldset">
          <legend>Разделы</legend>
          {row?.profile && (
            <p className="muted">
              Разделы магазина меняются в пункте «Состав данных».
            </p>
          )}
          {Object.entries(options.scopes).map(([value, label]) => {
            const scope = value as ClientInput["scopes"][number];
            return (
              <label className="site-check" key={scope}>
                <Checkbox
                  label={label}
                  disabled={
                    !allowsScope(draft.kind, scope) ||
                    (!!row?.profile &&
                      shopScopes.some((shopScope) => shopScope === scope))
                  }
                  checked={draft.scopes.includes(scope)}
                  onChange={(checked) =>
                    setDraft({
                      ...draft,
                      scopes: checked
                        ? [...draft.scopes, scope]
                        : draft.scopes.filter((s) => s !== scope),
                    })
                  }
                />
                {label}
              </label>
            );
          })}
        </fieldset>
        {draft.kind === "browser" && (
          <Textarea
            label="Разрешённые сайты, по одному в строке"
            hint="Укажите адрес вида https://example.ru без пути и завершающей косой черты. Добавьте отдельно адрес предпросмотра Tilda."
            value={originLines}
            onChange={(e) => setOriginLines(e.target.value)}
          />
        )}
        {draft.kind !== "browser" && (
          <IPField value={ipLines} onChange={setIPLines} />
        )}
        <Input
          label="Запросов в минуту"
          hint="Лимит для этого ключа. При его превышении запросы получат статус 429."
          type="number"
          min={1}
          max={1200}
          required
          value={draft.rate_per_minute ?? ""}
          onChange={(e) =>
            setDraft({
              ...draft,
              rate_per_minute: e.target.valueAsNumber || null,
            })
          }
        />
        <Input
          label="Дата отзыва по сроку (UTC)"
          type="date"
          value={toDate(draft.expires_at)}
          onChange={(e) =>
            setDraft({
              ...draft,
              expires_at: e.target.value ? e.target.value + "T00:00:00Z" : null,
            })
          }
        />
        {save.error && <Failure error={save.error} />}
        <Button
          variant="primary"
          type="submit"
          busy={save.isPending}
          disabled={!draft.name.trim() || !draft.scopes.length}
        >
          Сохранить
        </Button>
      </form>
    </Dialog>
  );
}

export function IPField({
  value,
  onChange,
}: {
  value: string;
  onChange: (value: string) => void;
}) {
  return (
    <Textarea
      label="Разрешённые IP-адреса"
      hint="Узнайте у разработчика магазина IP-адрес сервера, с которого он будет забирать данные. Укажите IP или подсети CIDR, по одной в строке. Пустое поле разрешает все адреса."
      value={value}
      onChange={(event) => onChange(event.target.value)}
    />
  );
}

function CheckKey({ close }: { close: () => void }) {
  const [key, setKey] = useState("");
  const [origin, setOrigin] = useState("");
  const [format, setFormat] = useState<VerificationFormat>("site");
  const check = useMutation({
    gcTime: 0,
    mutationFn: () =>
      result(
        api.POST("/v3/settings/site/clients/check", {
          body: { key: key.trim(), origin: origin.trim() || null, format },
        }),
      ),
  });
  return (
    <Dialog
      open
      onOpenChange={(v) => !v && close()}
      title="Проверить ключ"
      description="Проверка выполняется на сервере платформы."
    >
      <form
        className="stack"
        onSubmit={(e) => {
          e.preventDefault();
          check.mutate();
        }}
      >
        <Input
          label="Ключ для проверки"
          type="password"
          autoComplete="off"
          required
          value={key}
          onChange={(e) => setKey(e.target.value)}
        />
        <Select
          label="Что проверить"
          value={format}
          options={Object.entries({
            site: "Витрина сайта",
            nomenclature: "Номенклатура магазина",
            ...feedFormats,
          }).map(([value, label]) => ({ value, label }))}
          onChange={(value) => {
            setFormat(value as VerificationFormat);
            check.reset();
          }}
        />
        {format === "site" && (
          <Input
            label="Адрес сайта для проверки"
            placeholder="https://slimteam.ru"
            value={origin}
            onChange={(e) => setOrigin(e.target.value)}
          />
        )}
        <Button variant="primary" type="submit" busy={check.isPending}>
          Проверить
        </Button>
        {check.error && <Failure error={check.error} />}
        {check.data && (
          <p role="status">
            {check.data.error ||
              `Товаров: ${check.data.count}. Разделы: ${check.data.scopes.join(", ")}`}
          </p>
        )}
      </form>
    </Dialog>
  );
}

function Tilda({ initial, close }: { initial: string; close: () => void }) {
  const [key, setKey] = useState(initial);
  const [used, setUsed] = useState(initial);
  const html = tildaBlock(location.origin, used);
  return (
    <Dialog
      open
      onOpenChange={(v) => !v && close()}
      title="Блок для Tilda"
      description="Вставьте HTML в блок T123 и опубликуйте страницу."
    >
      <div className="stack">
        <Input
          label="Ключ для сайта"
          type="password"
          autoComplete="off"
          value={key}
          onChange={(e) => setKey(e.target.value)}
        />
        <div className="site-actions">
          <Button disabled={!browserKey(key)} onClick={() => setUsed(key)}>
            Подставить ключ
          </Button>
          <Button onClick={() => void copySiteValue(html)}>Скопировать</Button>
        </div>
        <Textarea label="HTML для Tilda" value={html} readOnly rows={9} />
      </div>
    </Dialog>
  );
}
