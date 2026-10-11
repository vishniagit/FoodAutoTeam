# marketplace-sales

Самостоятельный Python 3.11+ пакет без runtime-зависимостей. Работает отдельно от FoodAutoTeam, устанавливается в любой Python-проект. Данные хранятся в SQLite, учет ведется в рублях с точностью до копейки.

## Быстрый старт

```bash
cd marketplace-sales
python -m venv .venv
# Linux/macOS: source .venv/bin/activate
# Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install -e .
cp .env.example .env
marketplace-sales import-csv example.csv
marketplace-sales summary --since 2026-10-01 --until 2026-10-31
```

В PowerShell вместо `cp` можно использовать `Copy-Item`. Заполните `.env` самостоятельно. Пакет читает переменные окружения процесса; `.env` автоматически не загружается. Другой проект может загрузить его через `python-dotenv` (`load_dotenv`) или передать значения конструкторам клиентов. `.env`, `.env.*`, базы и виртуальное окружение исключены из Git; `.env.example` остается в Git. Не используйте `git add -f .env`.

## Подключение к другому проекту

```bash
python -m pip install /path/to/FoodAutoTeam/marketplace-sales
# Или непосредственно из GitHub:
python -m pip install "git+https://github.com/vishniagit/FoodAutoTeam.git#subdirectory=marketplace-sales"
```

```python
from marketplace_sales import Ledger, Sale, WildberriesClient, OzonClient

with Ledger("sales.sqlite3") as ledger:
    ledger.import_sales([Sale("wb", "sale-123", "sku-1", "2026-10-10", 2, "1200.50")])
    print(ledger.summary())

# После загрузки переменных окружения:
# raw_page = WildberriesClient().sales_page("2026-10-01T00:00:00")
# raw_page = OzonClient().read("/v1/finance/accrual/by-day", {"date": "2026-10-10", "last_id": ""})
```

Можно скопировать каталог в отдельный репозиторий: зависимостей от родительского проекта нет.

## Формат учета

CSV UTF-8 с заголовком: `marketplace,external_id,sku,sold_at,quantity,amount,kind`.

- `marketplace`: `wb` или `ozon`; `kind`: `sale` или `return`.
- `external_id`: стабильный идентификатор операции; `sku`: идентификатор товара.
- `sold_at`: дата операции `YYYY-MM-DD`; количество — положительное целое.
- `amount`: общая сумма строки, а не цена единицы, неотрицательная, максимум два знака после точки.
- Возвраты вводятся положительными значениями с `kind=return` и вычитаются в итогах.
- Повторный импорт ключа `(marketplace, external_id, sku, kind)` обновляет строку без дублей. Несколько строк одного товара одной операции нужно предварительно объединить.
- Ошибка в любой строке отклоняет весь пакет. `summary` включает обе граничные даты.

Это учет суммы продаж за вычетом возвратов, а не прибыли или выплат: комиссии, доставка, налоги и себестоимость не рассчитываются.

## API

`WildberriesClient` получает одну сырую страницу продаж/возвратов; `OzonClient` выполняет только разрешенные запросы чтения списков отправлений и начислений (`/v1/finance/accrual/by-day`, `/types`, `/postings`). API-клиенты — слой подключения, а не готовая автоматическая синхронизация: преобразование ответов в `Sale`, пагинация, ограничения частоты запросов и расписание выполняются вызывающим проектом. Отправление Ozon нельзя автоматически считать продажей без проверки статуса; финансовые начисления нельзя складывать с продажами как одинаковые показатели.

Документация: [WB](https://dev.wildberries.ru/en/openapi/reports), [Ozon Seller API](https://docs.ozon.ru/api/seller/). Схему payload и актуальность методов проверяйте перед интеграцией. Ошибки HTTP возвращают только код, без токенов и содержимого ответа. Реальные запросы без пользовательских ключей не проверялись.

## Проверка

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
```

В PowerShell сначала `$env:PYTHONPATH="src"`, затем `python -m unittest discover -s tests -v`.
