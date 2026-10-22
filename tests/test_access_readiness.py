from apps.api.services.access_readiness import overview, OIDC_KEYS


def test_access_setup_reports_facts_without_secrets_or_switching_access(monkeypatch):
    monkeypatch.setenv('DEMO_MODE', 'true')
    for key in OIDC_KEYS: monkeypatch.delenv(key, raising=False)
    assert overview()['public_role_login'] and not overview()['oidc_configured']
    for key in (*OIDC_KEYS, 'OIDC_CLIENT_SECRET'): monkeypatch.setenv(key, 'private-fixture-value')
    result = overview()
    assert result['oidc_configured'] and result['public_role_login']
    assert 'private-fixture-value' not in str(result)
    assert result['activation_requires_owner_login']
