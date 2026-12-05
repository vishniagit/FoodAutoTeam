from apps.api.services import telegram_report as tg, telegram_report_delivery as delivery, telegram_report_settings as config


def test_system_alert_is_opt_in_and_never_raises(monkeypatch):
    sent = []
    monkeypatch.setattr(tg, 'call', lambda token, method, payload: sent.append((token, method, payload)))
    monkeypatch.setattr(config, 'secret_values', lambda: {'TELEGRAM_BOT_TOKEN': '1:fixture'})
    monkeypatch.setattr(config, 'destinations', lambda tenant: {'a': '-1001', 'b': '-1002:7'} if tenant == 'fixture' else {})
    monkeypatch.delenv('SYSTEM_HEALTH_TELEGRAM', raising=False)
    assert delivery.system_alert('fixture', 'text') == 0 and not sent
    monkeypatch.setenv('SYSTEM_HEALTH_TELEGRAM', 'true')
    assert delivery.system_alert('fixture', 'text') == 2
    assert [(p['chat_id'], p.get('message_thread_id')) for _, _, p in sent] == [('-1001', None), ('-1002', 7)]
    assert {(token, method, p['text']) for token, method, p in sent} == {('1:fixture', 'sendMessage', 'text')}
    assert delivery.system_alert('other', 'text') == 0
    def refuse(*args):
        raise tg.TelegramError(403, 'bot was kicked')
    monkeypatch.setattr(tg, 'call', refuse)
    assert delivery.system_alert('fixture', 'text') == 0
    monkeypatch.setattr(config, 'secret_values', lambda: {})
    assert delivery.system_alert('fixture', 'text') == 0
