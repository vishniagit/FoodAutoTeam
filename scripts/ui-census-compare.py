"""Compare two read-only DOM censuses. Exit 1 for alerts, 2 for invalid input."""
import argparse
import json
from pathlib import Path
import sys

COUNTS = ('rows', 'cards', 'charts', 'svg', 'inputs', 'text')
VOLATILE = {
    '/settings?tab=system': 'живой журнал системы и запросов',
}


def load(path):
    routes = json.loads(path.read_text(encoding='utf-8'))['routes']
    if not isinstance(routes, dict) or not routes:
        raise ValueError('перепись не содержит маршрутов')
    for route, metrics in routes.items():
        if not route.startswith('/') or not isinstance(metrics, dict):
            raise ValueError('неверная запись маршрута')
        if isinstance(metrics.get('failed'), str) and metrics['failed']:
            continue
        if (any(type(metrics.get(key)) is not int or metrics[key] < 0 for key in COUNTS)
                or not isinstance(metrics.get('h1'), str)
                or not isinstance(metrics.get('errors'), list)
                or not all(isinstance(error, str) for error in metrics['errors'])):
            raise ValueError('неверные метрики маршрута')
    return routes


def compare(before, after):
    alerts = []
    for route in sorted(before.keys() | after.keys()):
        old, new = before.get(route), after.get(route)
        if new is None:
            alerts.append((route, 'маршрут отсутствует в новой переписи'))
            continue
        if 'failed' in new or (old and 'failed' in old):
            for name, metrics in (('прежняя сборка', old), ('новая сборка', new)):
                if metrics and 'failed' in metrics:
                    alerts.append((route, f'{name}: {metrics["failed"]}'))
            continue
        new_errors = set(new['errors']) - set(old['errors'] if old else ())
        if new_errors:
            alerts.append((route, f'новые pageerror: {len(new_errors)}'))
        if old and old['h1'] != new['h1']:
            alerts.append((route, 'изменился h1'))
        if old and route not in VOLATILE:
            for key in ('rows', 'cards', 'charts'):
                if old[key] > 0 and new[key] == 0:
                    alerts.append((route, f'{key}: {old[key]} → 0'))
            if new['text'] * 2 < old['text']:
                alerts.append((route, f'длина текста: {old["text"]} → {new["text"]}'))
    return alerts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('before', type=Path)
    parser.add_argument('after', type=Path)
    args = parser.parse_args()
    try:
        before, after = load(args.before), load(args.after)
    except (OSError, TypeError, KeyError, ValueError) as error:
        print(f'Перепись DOM: не удалось прочитать метрики ({type(error).__name__}).', file=sys.stderr)
        return 2
    alerts = compare(before, after)
    for route, reason in alerts:
        print(f'{route}: {reason}')
    print(f'Перепись DOM: {len(before)} → {len(after)} маршрутов, тревог: {len(alerts)}.')
    return int(bool(alerts))


if __name__ == '__main__':
    sys.exit(main())
