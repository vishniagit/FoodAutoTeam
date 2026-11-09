import type {PageDefinition} from '../model';

export const settingsPages:PageDefinition[]=[
  {href:'/settings/notifications/telegram',label:'Отчёт Telegram',permission:'team.write',order:85.1,workspace:'settings',group:'rules',
   objectHref:'/settings/notifications',tabOrder:1,
   guide:{purpose:'Состав, адресаты и расписание отчёта Telegram с предпросмотром.',steps:['Проверьте подключение и владельца рассылки','Выберите состав, период, получателей и время','Проверьте предпросмотр и сохраните настройки']},knowledge:{code:'guide-settings',section:'rules'}},
  {href:'/settings/modules',label:'Модули',permission:'team.write',order:84.1,workspace:'settings',group:'rules',menuOrder:0.5,
   guide:{purpose:'Видимость разделов и инструментов для всей команды.',steps:['Найдите раздел или инструмент','Выберите, что показывать команде','Сохраните изменения; права пользователей продолжают действовать'],root:'/settings'},knowledge:{code:'guide-settings',section:'modules'}},
  {
    "href": "/settings",
    "label": "Настройки",
    "permission": "integrations.read",
    "order": 12,
    "workspace": "settings",
    "group": "connections",
    "menuOrder": 0,
    "guide": {
      "purpose": "Состояние подключений и рабочих правил.",
      "steps": [
        "Проверьте подключения",
        "Посмотрите правила и уведомления",
        "Откройте раздел, требующий настройки"
      ]
    },
    "knowledge": {
      "code": "guide-settings",
      "section": "purpose"
    }
  },
  {
    "href": "/settings/tools",
    "label": "Служебные инструменты",
    "order": 16,
    "workspace": "settings",
    "group": "tools",
    "menuOrder": 0,
    "guide": {
      "purpose": "Служебные инструменты, доступные вам по роли и правам.",
      "steps": [
        "Найдите инструмент по названию или разделу",
        "Откройте нужный инструмент",
        "Проверьте данные и выполните доступное действие"
      ],
      "root": "/settings"
    },
    "knowledge": {
      "code": "guide-settings",
      "section": "tools"
    }
  },
  {
    "href": "/settings/integrations",
    "label": "Подключения",
    "permission": "integrations.read",
    "order": 81,
    "workspace": "settings",
    "group": "connections",
    "menuOrder": 1,
    "guide": {
      "purpose": "Выключенный поток отличается от успешной загрузки; дата успеха не гарантирует полноту любого периода.",
      "steps": [
        "Выберите площадку, кабинет и поток",
        "Проверьте включение, дату загрузки и сообщение об ошибке",
        "Для 1С выберите файл или обмен по ключу; внешние подключения требуют отдельной настройки"
      ]
    },
    "knowledge": {
      "code": "guide-settings",
      "section": "integrations"
    }
  },
  {
    "href": "/settings/onec",
    "label": "1С: остатки склада",
    "permission": "integrations.read",
    "order": 82,
    "workspace": "settings",
    "group": "connections",
    "menuOrder": 2,
    "guide": {
      "purpose": "Ключ для передачи остатков со своего склада из 1С и инструкция для настройки обмена.",
      "steps": [
        "Выпустите ключ интеграции и передайте его в 1С",
        "Проверьте, когда и сколько остатков пришло",
        "Отзовите ключ, если он попал не к тем"
      ]
    },
    "knowledge": {
      "code": "guide-settings",
      "section": "onec"
    }
  },
  {
    "href": "/settings/automation",
    "label": "Автоматизация",
    "permission": "automation.write",
    "order": 83,
    "workspace": "settings",
    "group": "rules",
    "menuOrder": 3,
    "guide": {
      "purpose": "Наблюдение показывает сигналы, активный режим создаёт задачи. Проверка использует сохранённые настройки.",
      "steps": [
        "Выберите режим и допустимые пороги",
        "Сохраните изменения; обновление результатов не заменяет ваш черновик",
        "Явно запустите проверку и сверяйте результат со связанными задачами"
      ]
    },
    "knowledge": {
      "code": "guide-settings",
      "section": "automation"
    }
  },
  {
    "href": "/settings/access",
    "label": "Доступы",
    "permission": "team.write",
    "order": 84,
    "workspace": "settings",
    "group": "rules",
    "menuOrder": 0,
    "guide": {
      "purpose": "Матрица показывает права ролей. Назначение ролей выполняется в сотрудниках, расширенные политики доступны по разрешениям.",
      "steps": [
        "Сверьте, что роль видит, меняет и согласует",
        "Назначьте сотруднику нужные роли в разделе команды",
        "Расширенные ограничения проверяйте в их рабочем инструменте; просмотр матрицы ничего не сохраняет"
      ]
    },
    "knowledge": {
      "code": "guide-settings",
      "section": "rules"
    }
  },
  {
    "href": "/settings/notifications",
    "objectHref": "/settings/notifications",
    "tabOrder": 0,
    "objectLabel": "Уведомления",
    "objectOrder": 1,
    "label": "Уведомления",
    "permission": "notifications.read",
    "order": 85,
    "workspace": "settings",
    "group": "rules",
    "menuOrder": 1,
    "guide": {
      "purpose": "Сводки и настройки уведомлений по ролям.",
      "steps": [
        "Выберите роль",
        "Проверьте состав сводки",
        "Настройте канал и регулярность"
      ]
    },
    "knowledge": {
      "code": "guide-settings",
      "section": "rules"
    }
  },
  {
    "href": "/settings/system",
    "label": "Система",
    "permission": "audit.read",
    "order": 86,
    "workspace": "settings",
    "group": "control",
    "menuOrder": 0,
    "guide": {
      "purpose": "Состояние обработки, очередь и причины ошибок; изменение настройки не запускает ручной повтор события.",
      "steps": [
        "Проверьте дату состояния и остановленные события",
        "Исправьте причину и явно отправьте нужное событие на повтор",
        "Сохраните настройки по исходной версии; конфликт не заменяет ваши правки"
      ]
    },
    "knowledge": {
      "code": "guide-settings",
      "section": "control"
    }
  },
  {
    "href": "/settings/calendar",
    "label": "Рабочий график",
    "permission": "tasks.read",
    "order": 87,
    "workspace": "settings",
    "group": "rules",
    "menuOrder": 2,
    "guide": {
      "purpose": "Рабочие дни и часы, по которым считаются сроки задач.",
      "steps": [
        "Отметьте рабочие дни и часы",
        "Добавьте праздники и переносы",
        "Сохраните и проверьте пример срока"
      ]
    },
    "knowledge": {
      "code": "guide-settings",
      "section": "rules"
    }
  },
  {
    "href": "/settings/launch",
    "label": "Запуск системы",
    "permission": "team.read",
    "order": 88,
    "workspace": "settings",
    "group": "connections",
    "menuOrder": 3,
    "guide": {
      "purpose": "Что настроить и проверить перед ежедневной работой.",
      "steps": [
        "Откройте настройки, которых не хватает",
        "Исправьте их на указанном экране",
        "Отметьте проверки, сделанные командой"
      ]
    },
    "knowledge": {
      "code": "guide-settings",
      "section": "launch"
    }
  },
  {
    "href": "/settings/audit",
    "label": "Журнал действий",
    "permission": "audit.read",
    "order": 89,
    "workspace": "settings",
    "group": "control",
    "menuOrder": 1,
    "guide": {
      "purpose": "Кто, что и когда менял в системе.",
      "steps": [
        "Выберите раздел и период",
        "Найдите человека или номер документа",
        "Посмотрите подробности действия"
      ]
    },
    "knowledge": {
      "code": "guide-settings",
      "section": "control"
    }
  },
  {
    "href": "/settings/sessions",
    "label": "Сессии входа",
    "permission": "tasks.read",
    "order": 90,
    "workspace": "settings",
    "group": "control",
    "menuOrder": 2,
    "guide": {
      "purpose": "Где открыт вход в систему и до какого времени.",
      "steps": [
        "Проверьте свои открытые входы",
        "Завершите лишние или чужие сессии",
        "Руководитель проверяет вход всей команды"
      ]
    },
    "knowledge": {
      "code": "guide-settings",
      "section": "control"
    }
  }
];
