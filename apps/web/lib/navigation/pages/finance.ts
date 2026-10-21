import type {PageDefinition} from '../model';

export const financePages:PageDefinition[]=[
  {
    "href": "/finance",
    "label": "Финансы",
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
    "href": "/finance/wb-fees",
    "label": "Удержания WB",
    "permission": "finance.read",
    "order": 69.5,
    "workspace": "finance",
    "group": "results",
    "menuOrder": 3,
    "guide": {
      "purpose": "Сколько WB оставляет себе с продаж: комиссия, логистика, хранение и штрафы.",
      "steps": [
        "Посмотрите долю удержаний и как она меняется по неделям",
        "Проверьте логистику за штуку по товарам",
        "Сравните долю к выплате по товарам"
      ]
    },
    "knowledge": {
      "code": "guide-finance",
      "section": "wb-fees"
    }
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
    "href": "/finance/cashflow",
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
