# Очередь соединений во время выпуска web

`slimteam-demo-web.socket` постоянно держит `10.77.0.11:3001` и активирует
`slimteam-demo-web-activated.service`. Systemd передаёт
единственный listening descriptor как fd3. Node preload `scripts/socket-listener.cjs`
проверяет LISTEN_PID/LISTEN_FDS и передаёт fd3 только первому TCP `server.listen`,
который использует PORT. Другие listeners и дочерние процессы работают обычно.
Проверено с контрактом standalone Next 16.3.8: server.js меняет cwd на свой каталог,
а start-server вызывает `server.listen(port, hostname)`.

Publisher сохраняет общий `publication.lock` и дополнительно берёт EX на
`.tools/public-demo/web-handoff.lock` перед stop/rename. Socket activation ждёт SH
на этом файле в ExecStartPre. Рабочий каталог unit — стабильный public-demo,
поскольку cwd внутри release может исчезнуть до выполнения ExecStartPre.
EX отпускается перед start и health checks. При откате используется тот же порядок.
Socket во время обычного выпуска не останавливается. `FreeBind=yes` позволяет
заранее привязать только этот конкретный адрес, если WireGuard ещё поднимается;
wildcard-привязка не используется. API и Caddy не меняются.

## Однократный переход существующей службы

Выполняет оператор после проверки кандидата. Эти действия не входят в тесты
production-служб и не выполняются автоматически при обычной публикации.

1. Убедиться, что проверенный preload находится по пути из ExecStart.
2. Установить **только** `slimteam-demo-web-activated.service` и
   `slimteam-demo-web.socket` из этого каталога в `~/.config/systemd/user/`.
   Прежний `slimteam-demo-web.service` пока не заменять: исходный symlink в репозитории
   предназначен для состояния после перехода; publisher установит alias сам.
   Перечитать unit-файлы: `systemctl --user daemon-reload`. Действующий старый
   процесс при этом продолжает работу.
3. Включить автозапуск socket: `systemctl --user enable slimteam-demo-web.socket`.
   На этом шаге не использовать `--now`: старый процесс ещё владеет портом.
4. Выпустить проверенного кандидата:
   `.venv/bin/python scripts/publish_web.py <кандидат> --bootstrap-socket`.

Bootstrap под EX-lock получает прежний MainPID и отправляет SIGTERM только ему
через `systemctl kill`, без stop-job. Новый socket связан с другим, неактивным unit,
поэтому занимает порт сразу после закрытия старого listener и сохраняет новые
соединения во время graceful cleanup. При прежнем имени systemd отказывался бы
запустить socket до выхода старого процесса; параллельный stop/start этого не решает.
После выхода старого MainPID publisher меняет каталоги, сохраняет исходный unit в
`.tools/public-demo/slimteam-demo-web.service.before-socket` и атомарно заменяет
операционное имя symlink-ом на activated unit. Затем daemon-reload ещё под EX-lock,
освобождение lock, start и health checks. Существующие ссылки автозапуска по старому
имени сохраняются. `systemctl status/start/stop slimteam-demo-web` работают через
alias; `is-enabled` возвращает успешный статус `alias`, совместимый с preflight.
Во время восстановления bootstrap запускает activated unit напрямую, включая случай
ошибки установки alias: он может обслуживать старый bundle.

Первый переход всё равно имеет небольшой bind gap между закрытием старого listener
и стартом socket: повторная попытка через 100 мс плюс время работы systemd. Нулевой
перерыв для этого первого шага не обещается. Очередь уже покрывает оставшееся
graceful завершение старого процесса без его принудительного убийства.
Последующие выпуски запускаются без `--bootstrap-socket`; неактивный socket приводит
к отказу до stop/rename. Publisher также проверяет фактический Id старого имени в
systemd: он должен разрешаться в activated unit. Bootstrap допускается только для
неактивного нового target. При ошибке миграции alias проверка прежнего bundle может
пройти через activated unit, но перед следующим выпуском оператор должен исправить
alias; скрипт не продолжит работу с неполной миграцией. При неуспешном stop/start
публикация прерывается и пытается восстановить прежний web.

## Границы и проверка

Очередь TCP конечна (Backlog=4096, также действует лимит ядра). Она сохраняет новые
соединения во время restart, но не воспроизводит HTTP-запросы. Уже принятые старым
процессом запросы проходят его обычное graceful завершение. Исход прерванной
бизнес-записи нельзя исправлять автоматическим повтором POST. Остановка самого
socket, перезапуск хоста и превышение upstream timeout остаются отдельными случаями.

`tests/test_socket_activation.py` проверяет реальные POST до первого и между двумя
дочерними Node-процессами, переключение/откат publisher и bootstrap. Systemd-проверки
создают только уникальные временные user units в runtime-каталоге и используют
loopback; production-службы не затрагиваются. После проверки units удаляются.
