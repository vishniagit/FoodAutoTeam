const sections: Record<string, [tab: string, hint: string, article?: string]> =
  {
    sources: [
      "marketplace",
      "Сверьте продажи, возвраты и контрольные суммы по кабинетам.",
    ],
    costs: [
      "source",
      "Проверьте версии себестоимости, действовавшие в месяце.",
      "cogs",
    ],
    marketplace: [
      "marketplace",
      "Сверьте удержания и компенсации в отчётах площадок.",
    ],
    advertising: [
      "source",
      "Сверьте расход на рекламу и основание его расчёта.",
      "advertising",
    ],
    company: [
      "expenses",
      "Сверьте начисления по расходам команды и офиса.",
      "company_opex",
    ],
    execution: [
      "expenses",
      "Проверьте фулфилмент, доставку и списания за месяц.",
    ],
    financing: ["pnl", "Проверьте строки амортизации и процентов."],
    taxes: ["pnl", "Проверьте строки налогов и НДС."],
    close: ["pnl", "Проверьте сохранение формы и календарь закрытия."],
  };

const special: Record<string, [tab: string, hint: string, article?: string]> = {
  normalization: [
    "marketplace",
    "Проверьте нормализацию сохранённых начислений по кабинетам.",
  ],
  reconciliation: [
    "marketplace",
    "Сверьте контрольную сумму чистой выручки по кабинетам.",
  ],
  delivery_policy: [
    "source",
    "Проверьте основание учёта доставки и фулфилмента.",
    "delivery",
  ],
  self_buyouts: [
    "source",
    "Проверьте, как учтены самовыкупы в рекламных расходах.",
    "advertising",
  ],
  tax_settings: ["pnl", "Проверьте налоговый режим в форме месяца."],
  tax_date: [
    "pnl",
    "Сверьте дату начала действия налогового режима с месяцем.",
  ],
  calendar: ["pnl", "Проверьте выбранный месяц и возможность его закрытия."],
  form: ["pnl", "Проверьте, сохранена ли форма месяца."],
};

export function closingSource(
  month: string,
  step: string,
  issue?: {
    key: string;
    article?: string | null;
  },
) {
  const [tab, hint, article] = issue?.article
    ? ["source", "", issue.article]
    : (issue && special[issue.key]) || sections[step] || sections.close;
  const params = new URLSearchParams({ tab, month, closeStep: step });
  if (article) params.set(tab === "expenses" ? "pnl" : "source", article);
  return { href: `/finance?${params}`, hint };
}

export function closingReturn(month: string, step: string) {
  return `/finance?${new URLSearchParams({ tab: "close", month, closeStep: step })}`;
}
