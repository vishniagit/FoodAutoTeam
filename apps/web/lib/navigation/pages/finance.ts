import type {PageDefinition} from '../model';

export const financePages:PageDefinition[]=[
  {href:'/finance/requests',label:'Заявки и расходы',permission:'finance.read',order:72.1,workspace:'finance',group:'costs',menuOrder:0.5,
   guide:{purpose:'Согласование расходов, начисления по месяцам и отдельный учёт оплат.',steps:['Создайте заявку, распределите начисления и составьте график оплаты','Получите согласование руководителя и подтвердите факт услуги','Свяжите аванс или оплату из журнала; проверьте P&L и исполнение']},knowledge:{code:'guide-finance',section:'requests'}},
  {href:'/finance/calendar',label:'Деньги на 13 недель',permission:'finance.read',order:73.2,workspace:'finance',group:'payments',menuOrder:0,
   guide:{purpose:'Календарь фактических и ожидаемых движений денег на 13 недель.',steps:['Выберите дату начала; период начнётся с понедельника недели','Проверьте начальный остаток, предупреждения и поступления без даты','Раскройте неделю и перейдите к источнику; ожидание не означает оплату']},knowledge:{code:'guide-finance',section:'calendar'}},
  ...([
    ['','P&L','pnl','Доходы и расходы по месяцу начисления, полнота и выкладка прибыли.',['Выберите календарный месяц','Проверьте подтверждённые и предварительные итоги','Раскройте сумму или перейдите к заполнению и источникам']],
    ['/period','Динамика','pnl-period','Сравнение факта, базового плана и прогноза за несколько месяцев.',['Выберите интервал до 12 месяцев','Выберите показатель: заполненные строки, факт, план или прогноз','Сверьте полноту; кнопка «Скачать факт Excel» выгружает факт']],
    ['/auto','Источники','pnl-sources','Полнота отчётов, себестоимость и основания автоматических статей.',['Найдите неполные источники и откройте исходные данные','Сверьте рекламу, себестоимость и параметры учёта','Перепроверьте ручные суммы, если их источник изменился']],
    ['/manual','Заполнение','pnl-manual','Редактирование сумм, карточки статей и импорт в черновик месяца.',['Введите сумму и откройте карточку статьи через стрелку','Укажите основание и подтвердите проверку; импорт сначала идёт в черновик','Нажмите «Сохранить и пересчитать»; при конфликте сверьте актуальные данные']],
    ['/plan','План','pnl-plan','Рабочий план, утверждённая база и отдельный актуальный прогноз.',['Заполните и сохраните рабочий план','Руководитель утверждает базовый план с основанием','Для прогноза подставьте факт и согласованные заявки, проверьте суммы и сохраните причину']],
    ['/readiness','Закрытие месяца','pnl-close','Проверка готовности, закрытие месяца и история корректировок.',['Устраните перечисленные препятствия за завершённый месяц','Руководитель закрывает месяц с причиной; право записи само по себе недостаточно','Для исправления руководитель открывает корректировку; старый срез остаётся в истории']],
  ] as const).map(([suffix,label,section,purpose,steps],i):PageDefinition=>({href:'/finance/pnl'+suffix,label,permission:'finance.read',order:10.2+i/100,workspace:'finance',group:'results',...(i===0?{menuOrder:0.5,objectLabel:'P&L',objectOrder:0.5}:{}),objectHref:'/finance/pnl',tabOrder:i,guide:{purpose,steps:[...steps]},knowledge:{code:'guide-finance',section}})),
  {href:'/finance/structure',label:'Структура',permission:'finance.read',order:10.1,workspace:'finance',group:'results',objectHref:'/finance',tabOrder:1,
   guide:{purpose:'Доли площадок, товара и расходов бизнеса в выручке и чистая прибыль.',steps:['Выберите период','Проверьте полноту источников','Раскройте статьи и сравните месяцы']},knowledge:{code:'guide-finance',section:'structure'}},
  ...([
    ['', 'Расчётный центр', 'Проверьте источники и выберите товар для расчёта.'],
    ['/sources', 'Документы и сверка', 'Загрузите документ и подтвердите связи строк с товарами.'],
    ['/costs', 'Расчёт себестоимости', 'Составьте стоимость из закупки, компонентов и упаковки.'],
    ['/economics', 'Экономика товара', 'Сравните затраты, прибыль и минимальную цену на площадке.'],
    ['/procurement', 'Расчёт закупки', 'Проверьте спрос, запас, поставки, срок годности и бюджет.'],
    ['/launch', 'Экономика новинки', 'Оцените бюджет запуска, окупаемость и дегустации.'],
    ['/budget', 'Бюджет и ДДС', 'Сопоставьте плановые поступления и платежи с доступными деньгами.'],
  ] as const).map(([suffix,label,purpose],i):PageDefinition=>({href:'/finance/calculations'+suffix,label,permission:'finance.read',
    order:75+i/10,workspace:'finance',group:'costs',...(i===0?{menuOrder:3,objectLabel:'Расчётный центр',objectOrder:8}:{}),objectHref:'/finance/calculations',tabOrder:i,
    guide:{purpose,steps:['Выберите товар и дату','Проверьте единицы и источники','Рассчитайте и сохраните результат']},knowledge:{code:'guide-finance',section:'calculations'}})),
  {
    "href": "/finance",
    "objectLabel": "Финансы",
    "objectOrder": 0,
    "objectHref": "/finance",
    "tabOrder": 0,
    "label": "Прибыль",
    "permission": "finance.read",
    "order": 10,
    "workspace": "finance",
    "group": "results",
    "menuOrder": 0,
    "guide": {
      "purpose": "Выручка, удержания и прибыль за период.",
      "steps": [
        "Выберите период",
        "Проверьте полноту расходов и себестоимости",
        "Изучите прибыль по товарам"
      ]
    },
    "knowledge": {
      "code": "guide-finance",
      "section": "overview"
    }
  },
  {
    "href": "/products/costs",
    "label": "Себестоимость товаров",
    "permission": "finance.read",
    "order": 33,
    "workspace": "finance",
    "group": "costs",
    "menuOrder": 1,
    "guide": {
      "purpose": "Стоимость за единицу для экономики товара; это отдельные данные от расчёта конкретной партии.",
      "steps": [
        "Введите сумму или подставьте строки из таблицы",
        "Проверьте неоднозначные и неизвестные артикулы, затем сохраните",
        "При конфликте сохраните введённые суммы и сверьте исходные версии"
      ]
    },
    "knowledge": {
      "code": "guide-finance",
      "section": "costs"
    }
  },
  {
    "href": "/finance/unit",
    "label": "Юнит-экономика",
    "permission": "finance.read",
    "order": 68,
    "workspace": "finance",
    "group": "results",
    "menuOrder": 1,
    "guide": {
      "purpose": "Текущая цена, себестоимость и план прибыли каждого предложения.",
      "steps": [
        "Выберите текущие условия или планирование",
        "Откройте предложение и проверьте цену, себестоимость и расходы",
        "Задайте объём продаж и сравните товарный сценарий с P&L месяца"
      ]
    },
    "knowledge": {
      "code": "guide-finance",
      "section": "unit"
    }
  },
  {
    "href": "/finance/ozon-fees",
    "label": "Удержания Ozon",
    "permission": "finance.read",
    "order": 69,
    "workspace": "finance",
    "group": "results",
    "menuOrder": 2,
    "guide": {
      "purpose": "Сколько Ozon оставляет себе с продаж: комиссия, логистика и прочие услуги.",
      "steps": [
        "Посмотрите долю удержаний и как она меняется по неделям",
        "Проверьте товары, которые дороже возить со своего склада",
        "Сравните долю к выплате по товарам"
      ]
    },
    "knowledge": {
      "code": "guide-finance",
      "section": "ozon-fees"
    }
  },
  {
    "href": "/finance/wb",
    "label": "Финансы WB",
    "permission": "finance.read",
    "order": 69.5,
    "workspace": "finance",
    "group": "results",
    "menuOrder": 3,
    "objectLabel": "Финансы WB",
    "objectOrder": 7,
    "objectHref": "/finance/wb",
    "tabOrder": 0,
    "guide": {
      "purpose": "Полностью загруженные отчёты WB: выручка, удержания, начисления и экономика товаров.",
      "steps": [
        "Выберите период и проверьте полноту загрузки",
        "Сверьте динамику выручки, удержаний и начислений",
        "Откройте отчёт, товар или исходные операции"
      ]
    },
    "knowledge": {
      "code": "guide-finance",
      "section": "wb-fees"
    }
  },
  {
    "href": "/finance/wb/reports", "label": "Отчёты WB", "permission": "finance.read",
    "order": 69.6, "workspace": "finance", "group": "results", "objectHref": "/finance/wb", "tabOrder": 1,
    "guide": {"purpose": "Проверенные отчёты WB с номером, периодом и детализацией.", "steps": ["Выберите период", "Откройте полностью загруженный отчёт", "Сверьте начисления или скачайте CSV"]},
    "knowledge": {"code": "guide-finance", "section": "wb-fees"}
  },
  {
    "href": "/finance/wb/products", "label": "Товары WB", "permission": "finance.read",
    "order": 69.7, "workspace": "finance", "group": "results", "objectHref": "/finance/wb", "tabOrder": 2,
    "guide": {"purpose": "Выручка, удержания и валовая прибыль товаров WB.", "steps": ["Выберите полностью загруженный период", "Найдите товар и проверьте себестоимость", "Сравните результат и скачайте CSV"]},
    "knowledge": {"code": "guide-finance", "section": "wb-fees"}
  },
  {
    "href": "/finance/wb/operations", "label": "Операции WB", "permission": "finance.read",
    "order": 69.8, "workspace": "finance", "group": "results", "objectHref": "/finance/wb", "tabOrder": 3,
    "guide": {"purpose": "Продажи, возвраты и услуги WB с составом начисления по каждой операции.", "steps": ["Выберите период или отчёт", "Найдите операцию либо статью", "Проверьте состав начисления и выгрузите все строки отбора"]},
    "knowledge": {"code": "guide-finance", "section": "wb-fees"}
  },
  {
    "href": "/finance/wb-fees", "label": "Удержания WB", "redirectTo": "/finance/wb", "permission": "finance.read",
    "order": 69.9, "workspace": "finance", "group": "results",
    "guide": {"purpose": "Переход к финансам WB.", "steps": ["Откройте финансы WB", "Выберите период", "Проверьте отчёты и удержания"]},
    "knowledge": {"code": "guide-finance", "section": "wb-fees"}
  },
  {
    "href": "/finance/payouts",
    "label": "Выплаты",
    "permission": "finance.read",
    "order": 70,
    "workspace": "finance",
    "group": "payments",
    "menuOrder": 0,
    "guide": {
      "purpose": "Начисления площадок по расчётным периодам.",
      "steps": [
        "Выберите площадку",
        "Проверьте суммы и полноту периода",
        "Перейдите к сверке с поступлениями"
      ]
    },
    "knowledge": {
      "code": "guide-finance",
      "section": "payouts"
    }
  },
  {
    "href": "/finance/payouts/register",
    "label": "Сверка выплат",
    "permission": "finance.read",
    "order": 71,
    "workspace": "finance",
    "group": "payments",
    "menuOrder": 1,
    "guide": {
      "purpose": "Ожидаемые выплаты площадок и поступления по банковской выписке.",
      "steps": [
        "Выберите период выплаты и нажмите «Пришли деньги»",
        "Укажите сумму, дату, счёт и номер платёжки",
        "При разнице примите её или отметьте расхождение для проверки"
      ]
    },
    "knowledge": {
      "code": "guide-finance",
      "section": "payouts"
    }
  },
  {
    "href": "/finance/expenses",
    "label": "Расходы",
    "permission": "finance.read",
    "order": 72,
    "workspace": "finance",
    "group": "costs",
    "menuOrder": 0,
    "guide": {
      "purpose": "Общие расходы бизнеса и удержания площадок учитываются отдельно.",
      "steps": [
        "В «Журнале» укажите дату платежа, месяц начисления, счёт, вид операции и статью",
        "Для согласования будущего расхода откройте «Заявки и расходы»; оплату связывайте с существующей операцией журнала",
        "Проверьте «На проверке», начисления по статьям и движение денег; связанные оплаты не создавайте повторно"
      ]
    },
    "knowledge": {
      "code": "guide-finance",
      "section": "expenses"
    }
  },
  {
    "href": "/finance/supplier-payments",
    "label": "Оплаты поставщикам",
    "permission": "procurement.read",
    "order": 73,
    "workspace": "finance",
    "group": "payments",
    "menuOrder": 2,
    "guide": {
      "purpose": "Платёжные условия и факты оплаты закупок.",
      "steps": [
        "Выберите заказ",
        "Проверьте этапы, суммы и сроки",
        "Откройте план или факт оплаты"
      ]
    },
    "knowledge": {
      "code": "guide-finance",
      "section": "supplier-payments"
    }
  },
  {
    href:'/finance/cashflow',label:'Оплаты поставщикам',permission:'procurement.read',
    redirectTo:'/finance/supplier-payments',order:73.1,workspace:'finance',group:'payments',
    guide:{purpose:'Прежний адрес раздела оплат поставщикам; открывает актуальный платёжный журнал.',
      steps:['Перейдите к оплатам поставщикам','Проверьте этапы, суммы и сроки','Откройте план или факт оплаты']},
    knowledge:{code:'guide-finance',section:'supplier-payments'},
  },
  {
    "href": "/finance/lot-costs",
    "label": "Себестоимость партий",
    "permission": "finance.read",
    "order": 74,
    "workspace": "finance",
    "group": "costs",
    "menuOrder": 2,
    "guide": {
      "purpose": "Расчёт делит закупку и расходы на принятое количество, включая брак. Фиксация не создаёт проводки.",
      "steps": [
        "Выберите партию, документ закупки и дополнительные расходы",
        "Для общего счёта рассчитайте и сохраните доли 2–50 партий; сверяйте копейки",
        "Перенесите доли в свободные черновики и зафиксируйте расчёт; устаревшую базу проверьте отдельно"
      ]
    },
    "knowledge": {
      "code": "guide-finance",
      "section": "costs"
    }
  }
];
