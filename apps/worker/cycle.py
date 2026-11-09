"""Independent committed stages; bounded metadata without exception payloads."""
from apps.api.services.automation import scheduler_tick
from apps.api.services.event_worker import operations_delivery_tick, operations_scan_tick
from apps.api.services.queue_health import begin_cycle, finish_cycle, error_code
from apps.api.services.digest_worker import digest_tick
from apps.api.services.sales_signal_worker import tick as sales_signal_tick
from apps.api.services.forecast_quality_worker import tick as forecast_quality_tick
from apps.api.services.personal_delivery_worker import personal_delivery_tick
from apps.api.services.automatic_capture import tick as automatic_capture_tick
from apps.api.services.marketplace_work import tick as marketplace_tick
from apps.api.services.workspace_signals import tick as workspace_signals_tick
from apps.api.services.recurring_v2 import tick as recurring_tick
from apps.api.services.discovery import worker_tick as discovery_tick
from apps.api.services.lifecycle import tick as lifecycle_tick
from apps.api.services.autopilot_worker import tick as autopilot_tick
from apps.api.services.telegram_report_delivery import tick as telegram_report_tick
from apps.api.services.telegram_report_bot import tick as telegram_menu_tick


def run_cycle(engine):
    errors = {}
    cycles = {}
    delivery = {}
    scheduler = {}
    digests = {}
    sales_signals = {}
    forecast_quality = {}
    personal_delivery = {}
    automatic_capture = {}
    marketplace = {}
    discovery = {}
    lifecycle = {}
    try:
        cycles = begin_cycle(engine)
    except Exception as error:
        errors['heartbeat_start'] = error_code(error)
    autopilot = {}
    telegram_reports = {}
    telegram_menu = {}
    for stage, handler in (('scheduler', scheduler_tick), ('delivery', operations_delivery_tick), ('scan', operations_scan_tick), ('digests', digest_tick), ('sales_signals', sales_signal_tick), ('forecast_quality', forecast_quality_tick), ('personal_delivery', personal_delivery_tick), ('automatic_capture', automatic_capture_tick), ('marketplace', marketplace_tick), ('workspace_signals', workspace_signals_tick), ('recurring', recurring_tick), ('discovery', discovery_tick), ('lifecycle', lifecycle_tick), ('autopilot', autopilot_tick), ('telegram_reports', telegram_report_tick), ('telegram_menu', telegram_menu_tick)):
        try:
            result = handler(engine)
            if stage == 'delivery':
                delivery = result
            elif stage == 'scheduler':
                scheduler = result
            elif stage == 'digests':
                digests = result
            elif stage == 'sales_signals':
                sales_signals = result
                if result.get('failed'):errors[stage] = 'HANDLER_ERROR'
            elif stage == 'forecast_quality':
                forecast_quality = result
                if result.get('failed'):errors[stage] = 'HANDLER_ERROR'
            elif stage == 'personal_delivery':
                personal_delivery = result
            elif stage == 'marketplace':
                marketplace = result
                if result.get('failed'):errors[stage] = 'HANDLER_ERROR'
            elif stage == 'automatic_capture':
                automatic_capture = result
                if result.get('failed'):errors[stage] = 'HANDLER_ERROR'
            elif stage == 'discovery':
                discovery = result
                if result.get('failed'):errors[stage] = 'HANDLER_ERROR'
            elif stage == 'lifecycle':
                lifecycle = result
                if result.get('failed'):errors[stage] = 'HANDLER_ERROR'
            elif stage == 'autopilot':
                autopilot = result
                if result.get('failed'):errors[stage] = 'HANDLER_ERROR'
            elif stage == 'telegram_reports':
                telegram_reports = result
                if result.get('failed'):errors[stage] = 'HANDLER_ERROR'
            elif stage == 'telegram_menu':
                telegram_menu = result
                if result.get('status') in {'poll_failed','telegram_unavailable'}:errors[stage] = 'HANDLER_ERROR'
        except Exception as error:
            errors[stage] = error_code(error)
    try:
        finish_cycle(engine, cycles, not errors, error=next(iter(errors.values()), None), tenant_summaries=delivery.get('tenants', {}))
    except Exception as error:
        errors['heartbeat_finish'] = error_code(error)
    return {'scheduler': scheduler, 'delivery': delivery, 'digests': digests, 'sales_signals': sales_signals, 'forecast_quality': forecast_quality, 'personal_delivery': personal_delivery, 'automatic_capture': automatic_capture, 'marketplace': marketplace, 'discovery': discovery, 'lifecycle': lifecycle, 'autopilot': autopilot, 'telegram_reports':telegram_reports, 'telegram_menu':telegram_menu, 'errors': errors}
