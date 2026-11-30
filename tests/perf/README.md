# OPT. Синтетическая нагрузка

Генератор использует локальный PostgreSQL 18 и создаёт только новый кластер с приватным Unix-сокетом. Первый параметр каталога должен начинаться с `/tmp/codex-OPT-`. Если сборка PostgreSQL установлена в другом месте, укажите `OPT_PG_BIN`, `OPT_PG_SHARE` и `OPT_PG_LIB`.

```bash
opt_root=/tmp/codex-OPT-perf
opt_url=$(bash tests/perf/opt_cluster.sh start "$opt_root" | tail -n 1)
export DATABASE_URL="$opt_url" TMPDIR="$opt_root" PYTHONDONTWRITEBYTECODE=1
```

Дата запуска по умолчанию берётся по Москве. Её можно передать третьим аргументом после каталога. Четвёртый аргумент задаёт длину поля данных страницы синхронизации. Значение по умолчанию 256 байт экономит tmpfs при обычном замере. Значение около 21 000 байт подходит для отдельной проверки объёма TOAST. До и после используйте один стенд и одну московскую дату.

Снимите «до» из архива исходной ревизии с тем же скриптом замера.

```bash
opt_python="$PWD/.venv/bin/python"
mkdir -p "$opt_root/baseline/tests/perf"
git archive ae978fff apps/api alembic.ini | tar -xf - -C "$opt_root/baseline"
cp tests/perf/opt_benchmark.py "$opt_root/baseline/tests/perf/"
(cd "$opt_root/baseline" && "$opt_python" -m tests.perf.opt_benchmark "$opt_root/before.json" --profile)
"$opt_python" -m tests.perf.opt_benchmark "$opt_root/after.json" --compare "$opt_root/before.json" --related-warm
bash tests/perf/opt_cluster.sh stop "$opt_root"
```

По умолчанию измеряются 20 последовательных HTTP-запросов на режим через ASGI и штатную cookie-аутентификацию. Холодный режим очищает прикладные кеши и снимки учебной компании перед каждым запросом. Тёплый начинается с отдельного запроса, при необходимости сводку публикует штатная функция воркера. Штатные кеши PostgreSQL сохраняются. Счётчик SQL включает выполненные SQLAlchemy команды в запросе, в том числе запросы аутентификации и записи кеша. `--related-warm` измеряет также холодный экран при готовом снимке источника. `--compare` сравнивает весь JSON после исключения служебных меток верхнего уровня. Расчёты, периоды, порядок элементов и причины пропусков сравниваются.

При проверке прав тренажёр использует только синтетическую учётную запись. Для Playwright нужен тот же кластер, локальный API, собранный фронтенд, `OPT_BROWSER=1` и локальная обработка запроса на снимок аномалий через `platform_snapshots.refresh`. После проверок остановите частный кластер и удалите каталог замера.
