"""Offline Russian production calendar, five-day week, 2026–2027.

Transfers: Government decrees 1466 (24.09.2025), 1187 (17.09.2026).
No network access is needed to compute a deadline.
"""
from datetime import date


def russian_overrides():
    holidays = {}
    for year in (2026, 2027):
        for month, days in ((1, range(1, 9)), (2, [23]), (3, [8]),
                            (5, [1, 9]), (6, [12]), (11, [4])):
            for day in days:
                holidays[date(year, month, day).isoformat()] = False
    for day in ('2026-01-09', '2026-03-09', '2026-05-11', '2026-12-31',
                '2027-02-22', '2027-05-03', '2027-05-10', '2027-06-14',
                '2027-11-05', '2027-12-31'):
        holidays[day] = False
    holidays['2027-02-20'] = True
    return [{'date': day, 'working': working,
             'reason': 'Производственный календарь РФ 2026–2027: праздник или перенос'}
            for day, working in sorted(holidays.items())]


def working_day(config, day):
    overrides = {row['date']: row['working'] for row in config['overrides']}
    return overrides.get(day.isoformat(), day.weekday() in config['workweek'])
