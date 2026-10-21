import type {PageDefinition} from '../model';

export const teamPages:PageDefinition[]=[
  {
    "href": "/team",
    "label": "Команда",
    "permission": "team.read",
    "order": 11,
    "workspace": "team",
    "group": "people",
    "menuOrder": 0,
    "guide": {
      "purpose": "Роли, нагрузка и исполнители.",
      "steps": [
        "Выберите роль",
        "Посмотрите нагрузку и просрочки",
        "Откройте задачи или сотрудников"
      ]
    },
    "knowledge": {
      "code": "guide-team",
      "section": "workload"
    }
  },
  {
    "href": "/team/workload",
    "label": "Нагрузка",
    "permission": "tasks.read",
    "order": 75,
    "workspace": "team",
    "group": "people",
    "menuOrder": 2,
    "guide": {
      "purpose": "Задачи и сроки по ролям и источникам.",
      "steps": [
        "Сравните роли и источники",
        "Посмотрите просроченные задачи",
        "Откройте очередь для распределения работы"
      ]
    },
    "knowledge": {
      "code": "guide-team",
      "section": "workload"
    }
  },
  {
    "href": "/team/time",
    "label": "Время команды",
    "permission": "tasks.read",
    "order": 76,
    "workspace": "team",
    "group": "people",
    "menuOrder": 3,
    "guide": {
      "purpose": "Сколько времени уходит на задачи по сотрудникам и видам работы.",
      "steps": [
        "Выберите период",
        "Сравните сотрудников и виды работы",
        "Откройте самые долгие задачи"
      ]
    },
    "knowledge": {
      "code": "guide-team",
      "section": "workload"
    }
  },
  {
    "href": "/team/processes",
    "label": "Процессы",
    "permission": "tasks.read",
    "order": 78,
    "workspace": "team",
    "group": "processes",
    "menuOrder": 0,
    "guide": {
      "purpose": "Описание этапов отдельно от запуска, создающего задачи по сохранённой версии.",
      "steps": [
        "Проверьте этапы, ответственных и ссылки на инструкции",
        "Явно запустите процесс для конкретной работы",
        "При неизвестном результате проверьте запуски; повтор не отправляйте вслепую"
      ]
    },
    "knowledge": {
      "code": "guide-team",
      "section": "processes"
    }
  },
  {
    "href": "/team/knowledge",
    "label": "База знаний",
    "permission": "tasks.read",
    "order": 79,
    "workspace": "team",
    "group": "processes",
    "menuOrder": 1,
    "guide": {
      "purpose": "Регламенты и инструкции для команды.",
      "steps": [
        "Найдите нужный материал",
        "Проверьте актуальную версию",
        "Прочитайте инструкцию или уточните документ"
      ]
    },
    "knowledge": {
      "code": "guide-team",
      "section": "knowledge"
    }
  },
  {
    "href": "/team/people",
    "label": "Сотрудники",
    "permission": "team.read",
    "order": 80,
    "workspace": "team",
    "group": "people",
    "menuOrder": 1,
    "guide": {
      "purpose": "Роли определяют доступ и очередь работы. Создание записи не отправляет приглашение: для входа нужна привязка ID.",
      "steps": [
        "Добавьте сотрудника и выберите роли",
        "Укажите ID существующего входа; пустой ID не даёт войти",
        "Проверьте предупреждение: отключение или смена роли возвращает задачи в очередь"
      ]
    },
    "knowledge": {
      "code": "guide-team",
      "section": "people"
    }
  }
];
