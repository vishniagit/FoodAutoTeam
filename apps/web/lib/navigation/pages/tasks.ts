import type {PageDefinition} from '../model';

const taskGuide:PageDefinition['guide']={
  "purpose": "Соберите очередь работы и выделите ближайшие сроки.",
  "steps": [
    "Выберите доску, карточки или список",
    "Найдите задачу и уточните фильтры",
    "Проверьте детали и обновите статус"
  ]
};

export const tasksPages:PageDefinition[]=[
  {
    "href": "/tasks",
    "label": "Задачи команды",
    "permission": "tasks.read",
    "order": 1,
    "workspace": "tasks",
    "group": "work",
    "guide": taskGuide,
    "knowledge": {
      "code": "guide-tasks",
      "section": "tasks"
    }
  },
  {
    "href": "/tasks?scope=mine",
    "label": "Мои задачи",
    "permission": "tasks.read",
    "order": 2,
    "workspace": "tasks",
    "group": "work",
    "menuOrder": 0,
    "guide": taskGuide,
    "knowledge": {
      "code": "guide-tasks",
      "section": "tasks"
    }
  },
  {
    "href": "/tasks?scope=team",
    "label": "Задачи команды",
    "permission": "tasks.read",
    "order": 3,
    "workspace": "tasks",
    "group": "work",
    "menuOrder": 1,
    "guide": taskGuide,
    "knowledge": {
      "code": "guide-tasks",
      "section": "tasks"
    }
  },
  {
    "href": "/tasks/calendar",
    "label": "Календарь",
    "permission": "tasks.read",
    "order": 4,
    "workspace": "tasks",
    "group": "work",
    "menuOrder": 2,
    "guide": {
      "purpose": "Сроки открытых задач по датам, в московском времени.",
      "steps": [
        "Выберите месяц или неделю",
        "Найдите задачу или выберите день",
        "Откройте задачу, чтобы изменить срок"
      ],
      "root": "/tasks"
    },
    "knowledge": {
      "code": "guide-tasks",
      "section": "calendar"
    }
  },
  {
    "href": "/operations",
    "label": "Контроль отклонений",
    "permission": "tasks.read",
    "order": 20,
    "workspace": "tasks",
    "group": "control",
    "menuOrder": 0,
    "guide": {
      "purpose": "Отклонения по разработке, поставкам, качеству, финансам и B2B с основаниями и ответственными.",
      "steps": [
        "Выберите направление и проверьте исходные данные",
        "Откройте рабочий блок и выполните следующий шаг",
        "Настройте внутренние задачи и найдите нужный регламент"
      ],
      "root": "/tasks"
    },
    "knowledge": {
      "code": "guide-tasks",
      "section": "control"
    }
  },
  {
    "href": "/operations/autopilot",
    "label": "Автопилот",
    "permission": "autopilot.read",
    "order": 21,
    "workspace": "tasks",
    "group": "control",
    "menuOrder": 1,
    "guide": {
      "purpose": "Управление решениями по прибыли и наличию с проверкой данных, лимитами и подтверждением результата.",
      "steps": [
        "Проверьте готовность всего ассортимента и подтвердите экономику",
        "Сохраните правила в наблюдении и оцените предлагаемые действия",
        "Включите согласование или автоматическое выполнение и контролируйте исключения"
      ],
      "root": "/operations"
    },
    "knowledge": {
      "code": "guide-tasks",
      "section": "autopilot"
    }
  },
  {
    "href": "/team/rules",
    "label": "Правила задач",
    "permission": "tasks.read",
    "order": 77,
    "workspace": "tasks",
    "group": "setup",
    "menuOrder": 2,
    "guide": {
      "purpose": "Какие задачи ставит система, успевают ли их делать и не дёргается ли правило.",
      "steps": [
        "Начните с блока «Что поправить»",
        "Назначьте ответственных за висящие задачи",
        "Включите нужные правила в «Автоматизации»"
      ]
    },
    "knowledge": {
      "code": "guide-tasks",
      "section": "setup"
    }
  },
  {
    "href": "/tasks/approvals",
    "label": "Согласования",
    "permission": "approvals.read",
    "order": 91,
    "workspace": "tasks",
    "group": "work",
    "menuOrder": 3,
    "guide": {
      "purpose": "Решения, которые ждут проверки.",
      "steps": [
        "Выберите заявку",
        "Проверьте условия и актуальность",
        "Зафиксируйте решение с пояснением"
      ]
    },
    "knowledge": {
      "code": "guide-tasks",
      "section": "approvals"
    }
  },
  {
    "href": "/tasks/recurring",
    "label": "Повторяющиеся",
    "permission": "tasks.read",
    "order": 92,
    "workspace": "tasks",
    "group": "setup",
    "menuOrder": 0,
    "guide": {
      "purpose": "Регулярная работа по расписанию.",
      "steps": [
        "Проверьте исполнителя и периодичность",
        "Посмотрите следующую дату",
        "Настройте или остановите повторение"
      ]
    },
    "knowledge": {
      "code": "guide-tasks",
      "section": "setup"
    }
  },
  {
    "href": "/tasks/templates",
    "label": "Шаблоны",
    "permission": "tasks.read",
    "order": 93,
    "workspace": "tasks",
    "group": "setup",
    "menuOrder": 1,
    "guide": {
      "purpose": "Повторяющаяся работа с готовыми шагами и сроком.",
      "steps": [
        "Выберите роль",
        "Посмотрите шаги и когда задача считается выполненной",
        "Поставьте задачу по шаблону"
      ]
    },
    "knowledge": {
      "code": "guide-tasks",
      "section": "setup"
    }
  }
];
