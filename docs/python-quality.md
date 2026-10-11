# Проверки Python

Установка development-зависимостей: `.venv/Scripts/python.exe -m pip install -r requirements-dev.txt`. Эти инструменты не добавлены в рабочий API-образ. Зафиксированы Ruff0.14.2, mypy1.18.2 и их дополнительные зависимости; существующий production lock остаётся отдельным.

`python -m ruff check apps/api apps/worker scripts` проверяет критические ошибки выполнения E9/F63/F7/F82 по всей указанной области. Полный стиль/импорты/форматирование ещё не введены; это нельзя называть полным lint всех правил. Конфигурация pyproject.toml.

`python -m mypy` работает в strict для services/ai_policy.py: типизирована граница маршрутизации, допустимых чисел и подготовки отзывов. follow_imports=skip ограничивает проверку этой областью; API/SQLAlchemy-домены целиком строгую проверку типов ещё не проходят. Расширять охват по мере типизации, не скрывать ошибки общим ignore.

Обе команды добавлены в CI перед pytest. Локально проходят; фактический GitHub CI в этом окружении не запускался. `compileall` проверяет синтаксис дополнительно и не заменяет линтер/типы.

Настройки Ruff сверены с официальной документацией: https://docs.astral.sh/ruff/configuration/ .

## Расширение v0.21

Strict mypy теперь проверяет семь файлов: ai_policy, ai_prompt_runtime, request_limits, request_limits_http, request_metrics, domains/request_metrics и http_observability. Полный API всё ещё не типизирован строго. Библиотеки Pydantic/SQLAlchemy проверяются через normal imports; остальные legacy imports ограничены skip. Проверенные локальные результаты: seven files без ошибок, без общего ignore-errors. HTTP integration проверяется отдельными тестами настоящего приложения.

## Текущий охват v0.26

К этим семи файлам добавлены services/request_body_limit.py и services/pagination.py: текущая strict-проверка охватывает девять файлов и проходит без ошибок. Это не типизация всех бизнес-доменов. Ruff с указанными runtime-правилами и эвристический сканер текущего текстового дерева проходят; сканер не проверяет Git-историю и не доказывает отсутствие всех секретов.
