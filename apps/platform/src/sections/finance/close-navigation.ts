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
    "Проверьте загрузку отчёта Яндекс Маркета и пересчитайте месяц.",
  ],
  reconciliation: [
    "marketplace",
    "Сверьте чистую выручку в отчётах площадок с контрольным расчётом.",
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
    provider?: string | null;
  },
) {
  if (issue?.provider) {
    if (issue.provider === "ym" && issue.article) {
      const params = new URLSearchParams({ tab: "source", month, closeStep: step, source: issue.article });
      return { href: `/finance?${params}`, hint: "Проверьте загрузку отчёта Яндекс Маркета в настройках синхронизации.", title: "Открыть начисления Яндекс Маркета" };
    }
    const provider = { wb: "WB", ozon: "Ozon", ym: "Яндекс Маркет" }[issue.provider] ?? "площадки";
    const params = new URLSearchParams({ tab: "marketplace", month, closeStep: step, provider: issue.provider });
    return { href: `/finance?${params}`, hint: "", title: `Открыть отчёт ${provider}` };
  }
  const [tab, hint, article] = issue?.article
    ? ["source", "", issue.article]
    : (issue && special[issue.key]) || sections[step] || sections.close;
  const params = new URLSearchParams({ tab, month, closeStep: step });
  if (article) params.set(tab === "expenses" ? "pnl" : "source", article);
  const destinations: Record<string, string> = {
    sales: "Проверить выручку", returns: "Проверить возвраты", other_income: "Проверить прочие доходы",
    cogs: "Проверить себестоимость", advertising: "Проверить расходы на рекламу",
    marketplace_costs: "Проверить удержания площадок", compensation: "Проверить компенсации площадок",
    company_opex: "Проверить расходы команды и офиса", fulfillment: "Проверить фулфилмент",
    delivery: "Проверить доставку", writeoffs: "Проверить списания",
    depreciation: "Проверить амортизацию", interest: "Проверить проценты",
    taxes: "Проверить налоги", vat_adjustment: "Проверить НДС",
  };
  const labels: Record<string, string> = {
    source: "Открыть состав статьи прибыли", marketplace: "Открыть отчёты площадок",
    pnl: "Открыть прибыль по месяцам", expenses: "Открыть журнал расходов",
  };
  return { href: `/finance?${params}`, hint, title: destinations[issue?.key ?? article ?? ""] ?? labels[tab] };
}

export function closingReturn(month: string, step: string) {
  return `/finance?${new URLSearchParams({ tab: "close", month, closeStep: step })}`;
}
