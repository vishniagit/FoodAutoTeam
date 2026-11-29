import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../../api/client";
import { result } from "../../shell/model";
import { Failure } from "../../ui/Operations";
import { Dialog } from "../../ui/overlays";
import { Button, Checkbox, Input, Select } from "../../ui/primitives";
import {
  initialProfile,
  profileFormats,
  profilePreset,
  profileScopes,
  type ProfileFormat,
  type ProfileOptions,
  type ShopProfile,
} from "./shop-model";
import {
  clientDraft,
  keys,
  shopScopes,
  type SiteClient,
  type SiteOptions,
} from "./site-model";

export function useProfileOptions() {
  return useQuery({
    queryKey: [...keys, "profile-options"],
    queryFn: () => result(api.GET("/v3/settings/site/clients/profile-options")),
  });
}

export function ShopProfileForm({
  options,
  profile,
  onChange,
  mode,
}: {
  options: ProfileOptions;
  profile: ShopProfile;
  onChange: (profile: ShopProfile) => void;
  mode: "feed" | "server";
}) {
  const [custom, setCustom] = useState(false);
  const statuses = profile.statuses ?? ["active"];
  const categories = [
    ...new Set([...options.categories, ...(profile.categories ?? [])]),
  ];
  return (
    <div className="shop-profile-layout">
      <div className="stack">
        <Select
          label="Состав данных"
          options={[
            ...options.presets.map(({ id, label }) => ({ value: id, label })),
            { value: "custom", label: "Свой набор" },
          ]}
          value={custom ? "custom" : profilePreset(options, profile)}
          onChange={(value) => {
            const preset = options.presets.find(({ id }) => id === value);
            setCustom(!preset);
            if (preset) onChange({ ...profile, groups: preset.groups });
          }}
        />
        <fieldset className="site-fieldset">
          <legend>Группы данных</legend>
          {options.groups.map(({ id, label, fields }) => (
            <div className="shop-group" key={id}>
              <Checkbox
                label={label}
                showLabel
                checked={profile.groups.includes(id)}
                disabled={id === "ids"}
                onChange={(checked) => {
                  const groups = profile.groups.filter((group) => group !== id);
                  if (checked) groups.push(id);
                  setCustom(false);
                  onChange({ ...profile, groups });
                }}
              />
              <small className="muted">{fields.join(", ")}</small>
            </div>
          ))}
        </fieldset>
        <fieldset className="site-fieldset">
          <legend>Какие товары</legend>
          {Object.entries(options.statuses).map(([key, label]) => {
            const status = key as (typeof statuses)[number];
            return (
              <Checkbox
                key={key}
                label={label}
                showLabel
                checked={statuses.includes(status)}
                disabled={statuses.length === 1 && statuses.includes(status)}
                onChange={(checked) =>
                  onChange({
                    ...profile,
                    statuses: checked
                      ? [...statuses, status]
                      : statuses.filter((value) => value !== status),
                  })
                }
              />
            );
          })}
          <Checkbox
            label="Включить компоненты"
            showLabel
            checked={profile.include_components ?? false}
            onChange={(value) =>
              onChange({ ...profile, include_components: value })
            }
          />
          {categories.length > 0 && (
            <details>
              <summary>
                Категории платформы ·{" "}
                {profile.categories?.length
                  ? `выбрано ${profile.categories.length}`
                  : "все"}
              </summary>
              <div className="stack shop-categories">
                {categories.map((name) => (
                  <Checkbox
                    key={name}
                    label={name}
                    showLabel
                    checked={profile.categories?.includes(name) ?? false}
                    onChange={(checked) =>
                      onChange({
                        ...profile,
                        categories: checked
                          ? [...(profile.categories ?? []), name]
                          : profile.categories?.filter(
                              (value) => value !== name,
                            ),
                      })
                    }
                  />
                ))}
                {!!profile.categories?.length && (
                  <Button
                    type="button"
                    onClick={() => onChange({ ...profile, categories: [] })}
                  >
                    Все категории
                  </Button>
                )}
              </div>
            </details>
          )}
        </fieldset>
        <fieldset className="site-fieldset">
          <legend>Остатки</legend>
          <Select
            label="Показывать 0, если снимок устарел"
            value={
              profile.zero_when_stale == null
                ? "default"
                : String(profile.zero_when_stale)
            }
            options={[
              { value: "default", label: "По общей настройке" },
              { value: "true", label: "Да" },
              { value: "false", label: "Нет" },
            ]}
            onChange={(value) =>
              onChange({
                ...profile,
                zero_when_stale: value === "default" ? null : value === "true",
              })
            }
          />
          <Input
            label="Максимум остатка, шт."
            hint="Пустое поле оставляет остаток без ограничения по ключу."
            type="number"
            min={0}
            max={1000000}
            value={profile.max_units ?? ""}
            onChange={(event) =>
              onChange({
                ...profile,
                max_units:
                  event.target.value === "" ? null : event.target.valueAsNumber,
              })
            }
          />
        </fieldset>
        <fieldset className="site-fieldset">
          <legend>Формат CSV</legend>
          <Select
            label="Разделитель CSV"
            value={profile.csv_delimiter ?? ";"}
            options={[
              { value: ";", label: "Точка с запятой (;)" },
              { value: ",", label: "Запятая (,)" },
            ]}
            onChange={(value) =>
              onChange({ ...profile, csv_delimiter: value === "," ? "," : ";" })
            }
          />
          <Select
            label="Заголовки CSV"
            value={profile.csv_headers ?? "ru"}
            options={[
              { value: "ru", label: "Русские" },
              { value: "machine", label: "Машинные" },
            ]}
            onChange={(value) =>
              onChange({
                ...profile,
                csv_headers: value === "machine" ? "machine" : "ru",
              })
            }
          />
        </fieldset>
      </div>
      <ProfilePreview options={options} profile={profile} mode={mode} />
    </div>
  );
}

function ProfilePreview({
  options,
  profile,
  mode,
}: {
  options: ProfileOptions;
  profile: ShopProfile;
  mode: "feed" | "server";
}) {
  const [format, setFormat] = useState<ProfileFormat>();
  const scopes = profileScopes(options, profile);
  const formats = profileFormats(scopes, mode);
  const selected =
    formats.find(({ value }) => value === format)?.value ?? formats[0].value;
  const response = useQuery({
    queryKey: [...keys, "profile-preview", selected, scopes, profile],
    queryFn: ({ signal }) =>
      result(
        api.POST("/v3/settings/site/clients/profile-preview", {
          body: { profile, scopes, format: selected },
          signal,
        }),
      ),
    gcTime: 0,
    enabled:
      profile.max_units == null ||
      (Number.isInteger(profile.max_units) &&
        profile.max_units >= 0 &&
        profile.max_units <= 1000000),
  });
  return (
    <section className="stack shop-export-preview" aria-label="Предпросмотр">
      <h3>Предпросмотр</h3>
      <Select
        label="Формат предпросмотра"
        value={selected}
        options={formats}
        onChange={(value) =>
          setFormat(formats.find((entry) => entry.value === value)?.value)
        }
      />
      {response.isPending && response.fetchStatus !== "idle" && (
        <p role="status">Загружаем пример…</p>
      )}
      <Failure error={response.error} />
      {response.data && (
        <>
          <p className="muted">Поля · {response.data.fields.join(", ")}</p>
          {response.data.count === 0 && (
            <p>Нет данных для выбранных условий.</p>
          )}
          {(response.data.csv || response.data.count > 0) && (
            <pre
              role="region"
              tabIndex={0}
              aria-label="Первые пять строк выгрузки"
            >
              {response.data.csv ?? JSON.stringify(response.data.rows, null, 2)}
            </pre>
          )}
        </>
      )}
    </section>
  );
}

export function ShopProfileEditor({
  row,
  options,
  close,
}: {
  row: SiteClient;
  options: SiteOptions;
  close: () => void;
}) {
  const query = useProfileOptions();
  return (
    <Dialog
      open
      onOpenChange={(open) => !open && close()}
      title="Состав данных"
      description={row.name}
    >
      <Failure error={query.error} />
      {query.isPending && <p role="status">Загружаем настройки состава…</p>}
      {query.data && (
        <EditProfile
          row={row}
          options={options}
          profileOptions={query.data}
          close={close}
        />
      )}
    </Dialog>
  );
}

function EditProfile({
  row,
  options,
  profileOptions,
  close,
}: {
  row: SiteClient;
  options: SiteOptions;
  profileOptions: ProfileOptions;
  close: () => void;
}) {
  const cache = useQueryClient();
  const [profile, setProfile] = useState(() =>
    initialProfile(profileOptions, row),
  );
  const save = useMutation({
    mutationFn: () => {
      const otherScopes = row.scopes.filter(
        (scope) => !shopScopes.some((shopScope) => shopScope === scope),
      );
      return result(
        api.PUT("/v3/settings/site/clients/{identity}", {
          params: { path: { identity: row.id } },
          body: {
            ...clientDraft(options, row.kind, row),
            version: row.version,
            profile,
            scopes: [...otherScopes, ...profileScopes(profileOptions, profile)],
          },
        }),
      );
    },
    onSuccess: async () => {
      await cache.invalidateQueries({ queryKey: [...keys, "clients"] });
      close();
    },
  });
  return (
    <form
      className="stack"
      onSubmit={(event) => {
        event.preventDefault();
        save.mutate();
      }}
    >
      {!row.profile && (
        <p>
          После сохранения ключ применит выбранные группы и фильтры товаров.
        </p>
      )}
      <ShopProfileForm
        options={profileOptions}
        profile={profile}
        onChange={setProfile}
        mode={row.kind === "feed" ? "feed" : "server"}
      />
      <Failure error={save.error} />
      <div className="site-actions">
        <Button variant="primary" type="submit" busy={save.isPending}>
          Сохранить состав данных
        </Button>
      </div>
    </form>
  );
}
