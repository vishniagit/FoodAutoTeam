"""Deployment facts for access setup; never returns credential values."""
import os
from ..security import demo_enabled

OIDC_KEYS = ('OIDC_ISSUER', 'OIDC_CLIENT_ID', 'OIDC_REDIRECT_URI', 'OIDC_AUDIENCE')


def overview():
    fields = [{'key': key, 'configured': bool(os.getenv(key, '').strip())} for key in OIDC_KEYS]
    oidc_ready = all(field['configured'] for field in fields)
    return {'public_role_login': demo_enabled(), 'oidc_configured': oidc_ready,
            'client_secret_configured': bool(os.getenv('OIDC_CLIENT_SECRET', '').strip()),
            'fields': fields, 'named_login_url': '/auth/login' if oidc_ready else None,
            'activation_requires_owner_login': True,
            'steps': ['Выберите провайдера входа и ответственного за доступ.',
                      'Настройте реквизиты на сервере и разрешённый адрес возврата у провайдера.',
                      'Свяжите сотрудников с идентификаторами входа и назначьте роли.',
                      'Проверьте вход владельца, резервный доступ и права сотрудников.',
                      'После проверки отключите публичный выбор роли и отделите демонстрационные данные.']}
