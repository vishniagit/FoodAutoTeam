# RACI: независимая подготовка v47

Новые `raci_models.py`, `services/process_raci.py`, `domains/process_raci.py`
не подключены к runtime, общей Base или миграциям. Это явные ручные назначения,
не принятие компанией, не замена UAT и не изменение маршрутизации задач.
Исходные требования: 01.5 и 10.2. Роли — существующий конечный справочник
платформы, включая служебные `admin`/`viewer`; назначения не дают новых прав.

## Чтение

Все маршруты требуют `tasks.read`, tenant проверяется для карты и версии.
Снимок источника ограничен 500 узлами и 2 МиБ совокупного JSON структуры,
дорожек и связей. XML, внутренние каталожные снимки и произвольные поля не
возвращаются. SHA XML является зарегистрированным SHA, байты XML не перечитываются.

`GET /process-raci/{map_id}/versions/{number}/source`:

```json
{
  "map_id": "map", "map_version_id": "version", "map_number": 1,
  "map_head_version": 1, "current_map_number": 1, "current_sources": true,
  "source_hash": "64 lowercase hex", "registered_xml_sha256": "64 lowercase hex",
  "raci_revision": 0, "latest_revision_id": null,
  "scope": "all_normalized_nodes", "completeness_scope": "task_nodes",
  "nodes": [{"id":"step","name":"Шаг","kind":"manualTask","process_id":"p","scope_id":"p","requires_assignment":true}],
  "roles": [{"code":"buyer","name":"Закупщик"}],
  "unassigned_matrix": [{"node":{"id":"step","name":"Шаг","kind":"manualTask","process_id":"p","scope_id":"p","requires_assignment":true},"roles":{"R":[],"A":null,"C":[],"I":[]},"complete":false,"missing":["responsible_missing","accountable_missing"]}],
  "current_entries": [], "saved_assignment_source_state": "not_recorded",
  "company_accepted": false, "routing_changed": false,
  "source_basis": "immutable_map_structural_snapshot_and_registered_xml_digest_not_xml_rehash"
}
```

`current_entries` содержит последнюю безопасную сохранённую матрицу при совпадении
источника; иначе — `unassigned_matrix` (в примере поле сокращено). Состояние
`saved_assignment_source_state`: `available`, `not_recorded`, `invalid_or_capped`.
Все узлы видны. R/A требуются для task/userTask/manualTask/serviceTask/
businessRuleTask/sendTask/receiveTask/scriptTask/callActivity. События и шлюзы
помечены `requires_assignment:false`; отсутствие роли у них не делает матрицу
неполной. Карта без шагов задач остаётся неполной. R не выводится из дорожек.

`GET .../revisions/page?limit=25&cursor=...`: обычный ограниченный envelope
`items,next_cursor,has_more,limit,as_of,consistency,cursor_signed:false`.
Курсор связан с tenant, actor, ролями, правами и выбранной версией. В списке нет
JSON-снимков. Metadata:
`id,map_id,map_version_id,map_number,revision,actor,created_at,effective_on,
source_note,source_hash,snapshot_hash,state,request_hash,current_sources,
assignment_state,company_accepted:false,routing_changed:false`.
`state`: `complete|incomplete`; `assignment_state`: `latest|historical`.

`GET .../revisions/{revision_id}`: metadata + `integrity:verified|invalid` и
`snapshot` (null при повреждении). Snapshot: `source,effective_on,source_note,
entries,state,company_accepted:false,routing_changed:false,completeness_basis`.
Источник включает только идентификаторы версии, registered XML SHA, source hash,
scope и source_basis. Запись старой версии остаётся читаемой с
`current_sources:false` после появления новой версии карты. Старый RACI revision
того же источника явно `historical`.

## Явная запись

`POST .../revisions` требует дополнительно `automation.write` и роль head/admin.
Тело полностью замораживается при отправке:

```json
{
  "revision": 0, "map_head_version": 1, "source_hash": "64 lowercase hex",
  "effective_on": "2026-10-06", "source_note": "Результат обсуждения ролей",
  "assignments": [{"node_id":"step","R":["buyer"],"A":"head","C":["finance"],"I":["designer"]}],
  "idempotency_key": "fresh UUID"
}
```

Ввод ограничен 500 назначениями; R/C/I без повторов, только конечные роли,
A — одна роль или null. Пропущенные узлы записываются с пустыми ролями, а не
исчезают. Date 2000..2100 — объявленная дата записи, не активация регламента.
Неизвестные узлы/роли/поля и некорректный strict CAS дают 422. CAS источника,
головной версии и RACI revision проверяется под lock карты; несовпадение — 409.
В SQLite сначала берётся writer lease. Карта и задачи не изменяются.

Ответ 201 — metadata + `unchanged:boolean`. `request_hash` вычисляется сервером
по точному телу (не дополнительное поле запроса). Повтор с тем же ключом и телом
возвращает прежнюю запись; другое тело с тем же ключом — 409. Исторический replay
после новой карты возвращает `current_sources:false`, не создаёт новую запись.
UI должен сохранить неизменное тело и UUID при неопределённом сетевом результате.

Таблица append-only: ORM и SQL UPDATE/DELETE запрещены, JSON ≤2 МиБ;
последовательный revision уникален по tenant/immutable map version.
Шаблон миграции находится вне `migrations/versions`, ещё не применён.

Последняя редакция проверяется точным bounded запросом, без подмены более
старым снимком. При `invalid_or_capped` запись и replay блокируются 409 даже с
актуальными CAS. Неизвестные назначения не заменяются пустыми по умолчанию.
Отдельный явный механизм ремонта истории в этой подготовке не реализован.
