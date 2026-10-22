import {homePages} from './pages/home';
import {tasksPages} from './pages/tasks';
import {productsPages} from './pages/products';
import {new_productsPages} from './pages/new-products';
import {contentPages} from './pages/content';
import {salesPages} from './pages/sales';
import {supplyPages} from './pages/supply';
import {financePages} from './pages/finance';
import {teamPages} from './pages/team';
import {settingsPages} from './pages/settings';
import type {Instruction,NavItem,PageDefinition,WorkspaceSource} from './model';
export type {NavItem,PageDefinition,PageGuide,KnowledgeLink,WorkspaceSource} from './model';

/** Keeps command-search ordering stable while definitions live with their workspace. */
const supplierPayments=financePages.find(page=>page.href==='/finance/supplier-payments');
// Keep the redirected address registered for guards, guides and old bookmarks.
const legacyFinancePages:PageDefinition[]=supplierPayments?[{...supplierPayments,href:'/finance/cashflow',redirectTo:supplierPayments.href,menuOrder:undefined,order:73.1}]:[];
export const pageRegistry:PageDefinition[]=[homePages,tasksPages,productsPages,new_productsPages,contentPages,salesPages,supplyPages,financePages,legacyFinancePages,teamPages,settingsPages].flat().sort((a,b)=>a.order-b.order);

const taskInstruction:Instruction={
  "code": "guide-tasks",
  "label": "Главная и Задачи",
  "description": "Рабочий день, задачи, согласования и контроль"
};
export const startInstruction:Instruction={
  "code": "guide-start",
  "label": "Начало работы",
  "description": "Устройство программы, роли и общие правила"
};
export const workspaceRegistry:WorkspaceSource[]=[
  {
    "id": "home",
    "label": "Главная",
    "href": "/",
    "groups": [
      {
        "id": "day",
        "label": "Рабочий день"
      }
    ],
    "instruction": taskInstruction
  },
  {
    "id": "tasks",
    "label": "Задачи",
    "href": "/tasks?scope=team",
    "groups": [
      {
        "id": "work",
        "label": "Работа"
      },
      {
        "id": "setup",
        "label": "Настройка задач"
      },
      {
        "id": "control",
        "label": "Контроль"
      }
    ],
    "instruction": taskInstruction
  },
  {
    "id": "products",
    "label": "Товары",
    "href": "/products",
    "groups": [
      {
        "id": "catalog",
        "label": "Каталог"
      },
      {
        "id": "details",
        "label": "Связи и свойства"
      },
      {
        "id": "quality",
        "label": "Качество"
      }
    ],
    "instruction": {
      "code": "guide-products",
      "label": "Товары",
      "description": "Каталог, связи с площадками и качество данных"
    },
    "section": true
  },
  {
    "id": "new-products",
    "label": "Новые продукты",
    "href": "/products/new",
    "groups": [
      {
        "id": "research",
        "label": "Поиск"
      },
      {
        "id": "development",
        "label": "Разработка"
      }
    ],
    "instruction": {
      "code": "guide-new-products",
      "label": "Новые продукты",
      "description": "Исследования, идеи, разработки и образцы"
    },
    "section": true
  },
  {
    "id": "content",
    "label": "Контент и дизайн",
    "href": "/content",
    "groups": [
      {
        "id": "content",
        "label": "Контент и дизайн"
      }
    ],
    "instruction": {
      "code": "guide-content",
      "label": "Контент и дизайн",
      "description": "Материалы, изображения и оформление товаров"
    },
    "section": true
  },
  {
    "id": "sales",
    "label": "Продажи",
    "href": "/sales",
    "groups": [
      {
        "id": "overview",
        "label": "Сводка"
      },
      {
        "id": "analytics",
        "label": "Аналитика"
      },
      {
        "id": "pricing",
        "label": "Цены и реклама"
      },
      {
        "id": "customers",
        "label": "Покупатели"
      },
      {
        "id": "wholesale",
        "label": "Оптовые клиенты"
      }
    ],
    "instruction": {
      "code": "guide-sales",
      "label": "Продажи",
      "description": "Результаты, цены, отзывы и оптовые клиенты"
    },
    "section": true,
    "maxGroups": 5
  },
  {
    "id": "supply",
    "label": "Закупки и склад",
    "href": "/supply",
    "groups": [
      {
        "id": "planning",
        "label": "Планирование"
      },
      {
        "id": "operations",
        "label": "Заказы и отгрузки"
      },
      {
        "id": "stock",
        "label": "Остатки"
      },
      {
        "id": "suppliers",
        "label": "Поставщики"
      }
    ],
    "instruction": {
      "code": "guide-supply",
      "label": "Закупки и склад",
      "description": "Пополнение, заказы, отгрузки и остатки"
    },
    "section": true
  },
  {
    "id": "finance",
    "label": "Финансы",
    "href": "/finance",
    "groups": [
      {
        "id": "results",
        "label": "Результаты"
      },
      {
        "id": "payments",
        "label": "Деньги"
      },
      {
        "id": "costs",
        "label": "Расходы и себестоимость"
      }
    ],
    "instruction": {
      "code": "guide-finance",
      "label": "Финансы",
      "description": "Прибыль, расходы, себестоимость и выплаты"
    },
    "section": true
  },
  {
    "id": "team",
    "label": "Команда",
    "href": "/team",
    "groups": [
      {
        "id": "people",
        "label": "Люди"
      },
      {
        "id": "processes",
        "label": "Процессы и знания"
      }
    ],
    "instruction": {
      "code": "guide-team",
      "label": "Команда",
      "description": "Сотрудники, нагрузка, процессы и знания"
    },
    "section": true
  },
  {
    "id": "settings",
    "label": "Настройки",
    "href": "/settings",
    "groups": [
      {
        "id": "connections",
        "label": "Подключения"
      },
      {
        "id": "rules",
        "label": "Правила"
      },
      {
        "id": "control",
        "label": "Контроль"
      },
      {
        "id": "tools",
        "label": "Служебные инструменты"
      }
    ],
    "instruction": {
      "code": "guide-settings",
      "label": "Настройки",
      "description": "Подключения, доступы и состояние системы"
    },
    "section": true
  }
];

export function navigationItem(page:NavItem):NavItem{
 return {href:page.href,label:page.label,...(page.permission?{permission:page.permission}:{}),...(page.anyPermissions?{anyPermissions:page.anyPermissions}:{}),...(page.redirectTo?{redirectTo:page.redirectTo}:{})};
}

/** Section URLs are metadata, including the historic /products/new entry. */
export function workspaceRoot(id:string){return workspaceRegistry.find(space=>space.id===id)?.href.split('?')[0]}
