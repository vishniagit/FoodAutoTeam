import type {PageDefinition} from '../model';

export const financePages:PageDefinition[]=[
  ...([['','P&L'],['/period','Динамика'],['/auto','Источники'],['/manual','Заполнение'],['/plan','План'],['/readiness','Закрытие месяца']] as const).map(([suffix,label],i):PageDefinition=>({href:'/finance/pnl'+suffix,label,permission:'finance.read',order:10.2+i/100,workspace:'finance',group:'results',...(i===0?{menuOrder:0.5,objectLabel:'P&L',objectOrder:0.5}:{}),objectHref:'/finance/pnl',tabOrder:i,guide:{purpose:'Месячный P&L: автоматические источники, отдельные ручные суммы и полнота.',steps:['Выберите месяц','Проверьте данные из системы','Заполните недостающие суммы и подтвердите основания']},knowledge:{code:'guide-finance',section:'pnl'}})),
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
      "purpose": "Сколько остаётся с одной проданной единицы.",
      "steps": [
        "Выберите площадку и товар",
        "Проверьте себестоимость и удержания",
        "Посмотрите предложения с низкой маржой"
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
        "На вкладке «Операционные» укажите дату, положительную сумму и статью; комментарий необязателен",
        "Для правки и удаления откройте действия записи; при конфликте обновите список",
        "Проверьте итог периода и прибыль после расходов в финансах; удержания и правила площадок доступны на отдельных вкладках"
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
