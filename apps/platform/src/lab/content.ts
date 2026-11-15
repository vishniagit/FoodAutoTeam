import { c } from "../i18n/real";
import { msg } from "../i18n/ru";
export { data, photoUrl } from "./model";
import type { SnapshotModel } from "./model";
export type Product = SnapshotModel["products"][number];
export type Task = Omit<
  SnapshotModel["tasks"][number],
  | "due"
  | "role"
  | "bucket"
  | "overdueDays"
  | "productId"
  | "source"
  | "rawStatus"
> &
  Partial<
    Pick<
      SnapshotModel["tasks"][number],
      | "due"
      | "role"
      | "bucket"
      | "overdueDays"
      | "productId"
      | "source"
      | "rawStatus"
    >
  >;
export const screens = [
  {
    id: "day",
    title: msg("moi_den"),
    subtitle: msg("glavnoe_chto_trebuet_vashego_vnimaniya"),
    section: msg("rabochee_mesto"),
    key: "h",
  },
  {
    id: "products",
    title: msg("tovary"),
    subtitle: msg("odin_katalog_dlya_treh_ploschadok"),
    section: msg("katalog"),
    key: "p",
  },
  {
    id: "product",
    title: c.productPage,
    subtitle: c.productSub,
    section: msg("katalog"),
    key: "",
  },
  {
    id: "factory",
    title: msg("fabrika_kartochek"),
    subtitle: msg("ot_tovara_do_gotovoi_kartochki"),
    section: msg("kontent"),
    key: "f",
  },
  {
    id: "editor",
    title: msg("redaktor"),
    subtitle: "Инфографика 900 × 1200",
    section: msg("kontent"),
    key: "e",
  },
  {
    id: "sales",
    title: msg("prodazhi"),
    subtitle: msg("rezultaty_i_vozmozhnosti_rosta"),
    section: msg("analitika"),
    key: "s",
  },
  {
    id: "reports",
    title: msg("konstruktor_otchetov"),
    subtitle: msg("soberite_otvet_na_svoi_vopros"),
    section: msg("analitika"),
    key: "r",
  },
  {
    id: "tables",
    title: msg("ii_tablica"),
    subtitle: msg("sebestoimost_rabochaya_tablica"),
    section: msg("analitika"),
    key: "a",
  },
  {
    id: "pnl",
    title: msg("finansy_p_l"),
    subtitle: msg("dohody_rashody_i_dostovernost_cifr"),
    section: msg("analitika"),
    key: "m",
  },
  {
    id: "tasks",
    title: msg("zadachi"),
    subtitle: msg("vse_chto_dvizhet_komandu_vpered"),
    section: msg("rabochee_mesto"),
    key: "t",
  },
] as const;
export type ScreenId = (typeof screens)[number]["id"];
export const roles = [
  { value: "head", label: msg("rukovoditel") },
  { value: "marketplace_manager", label: msg("menedzher_mp") },
  { value: "designer", label: msg("dizainer") },
];
export const markets = [
  { value: "all", label: msg("vse_ploschadki") },
  { value: "wb", label: "WB" },
  { value: "ozon", label: "Ozon" },
  { value: "ym", label: msg("yandeks_market") },
];
export const copy = {
  lab: msg("dizain_laboratoriya"),
  sample: "Снимок · 14 ноября",
  noData: msg("net_dannyh"),
  selectRow: msg("vybrat_stroku"),
  search: msg("poisk_i_komandy"),
  close: msg("zakryt"),
  cancel: msg("otmena"),
  save: msg("sohranit"),
  open: msg("otkryt"),
  prototypeSaved: msg("sohraneno_v_makete_na_etom_ustroistve"),
  previewNotice: msg("predprosmotr_maketa_zapros_v_kabinet_ne_otpravlyaetsya"),
};
