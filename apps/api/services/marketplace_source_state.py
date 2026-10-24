"""Tenant-scoped explanations of marketplace source availability."""
from sqlalchemy import select
from ..marketplace_work_models import MarketplaceAccount as Account, MarketplaceStream as Stream
from ..connectors.marketplace_work import CONTRACTS
from .marketplace_work import instant


def sources(db, tenant, kind):
    accounts = {row.id: row for row in db.scalars(select(Account).where(Account.tenant_id == tenant))}
    streams = list(db.scalars(select(Stream).where(Stream.tenant_id == tenant, Stream.kind == kind)))
    result = []
    providers = [('wb', 'WB'), ('ozon', 'Ozon')]
    if any(account.provider == 'ym' for account in accounts.values()): providers.append(('ym', 'Яндекс Маркет'))
    for provider, name in providers:
        own = [stream for stream in streams if stream.account_id in accounts and accounts[stream.account_id].provider == provider]
        enabled = any(stream.enabled for stream in own)
        successes = [instant(stream.last_success_at) for stream in own if stream.last_success_at]
        error = next((stream.error for stream in own if stream.error), None)
        if error:
            limitation = error
        elif (provider, kind) not in CONTRACTS:
            limitation = f'{name} не подключён: загрузка этих данных пока недоступна.'
        elif not enabled:
            limitation = f'{name} не подключён: выполните проверочную загрузку и включите поток в «Подключениях».'
        elif not successes:
            limitation = f'{name}: первая загрузка ещё не завершена.'
        else:
            limitation = None
        result.append({'provider': provider, 'name': name, 'enabled': enabled,
                       'updated_at': max(successes) if successes else None, 'limitation': limitation})
    return result
