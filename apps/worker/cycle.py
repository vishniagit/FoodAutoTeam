"""Independent committed stages; bounded metadata without exception payloads."""
import os
from apps.api.services.facts_v3 import tick as facts_tick
from apps.api.services.marketplace_analytics_worker import tick as marketplace_analytics_tick
from apps.api.services.report_schedules import tick as report_schedules_tick
from apps.api.models import now
from apps.api.services.committee_worker import tick as committee_tick
from apps.api.services.marketing_worker import tick as marketing_tick
from apps.api.services.automation import scheduler_tick
from apps.api.services.event_worker import operations_delivery_tick, operations_scan_tick
from apps.api.services.queue_health import begin_cycle, finish_cycle, error_code, stage_observation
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
from apps.api.services.autopilot_deferral import tick as autopilot_deferral_tick
from apps.api.services.mp_action_worker import tick as mp_actions_tick
from apps.api.services.mp_catalog import tick as mp_catalog_tick
from apps.api.services.telegram_report_delivery import tick as telegram_report_tick, system_alert
from apps.api.services.telegram_report_bot import tick as telegram_menu_tick
from apps.api.services.onec_stock import freshness_tick as onec_freshness_tick
from apps.api.services.pnl_validation import tick as financial_validation_tick
from apps.api.services.platform_snapshots import tick as platform_snapshots_tick
from apps.api.services.automations import tick as automations_tick
from apps.api.services.anomalies import tick as anomalies_tick
from apps.api.services.system_health import tick as system_health_tick
from apps.api.services.finance_sources import failing_sources
from apps.api.services.external_webhooks import tick as external_webhooks_tick
from apps.api.services.external_push import tick as external_push_tick


def system_health_stage(engine):
    # Composition root: health (core) gets the finance probe and the Telegram copy injected.
    return system_health_tick(engine, finance_probe=failing_sources, notify=system_alert)


def run_cycle(engine):
    errors, cycles, results, stages = {}, {}, {}, {}
    try:
        cycles = begin_cycle(engine)
    except Exception as error:
        errors['heartbeat_start'] = error_code(error)
    for stage, handler in (
        ('scheduler', scheduler_tick), ('delivery', operations_delivery_tick), ('scan', operations_scan_tick),
        ('digests', digest_tick), ('sales_signals', sales_signal_tick), ('forecast_quality', forecast_quality_tick),
        ('personal_delivery', personal_delivery_tick), ('automatic_capture', automatic_capture_tick),
        ('marketplace', marketplace_tick), ('facts_v3', facts_tick),
        ('marketplace_analytics', marketplace_analytics_tick), ('platform_snapshots', platform_snapshots_tick),
        ('report_schedules', report_schedules_tick), ('workspace_signals', workspace_signals_tick),
        ('recurring', recurring_tick), ('discovery', discovery_tick), ('lifecycle', lifecycle_tick),
        ('autopilot_deferral', autopilot_deferral_tick), ('autopilot', autopilot_tick), ('telegram_reports', telegram_report_tick),
        ('mp_actions', mp_actions_tick), ('mp_catalog', mp_catalog_tick),
        ('telegram_menu', telegram_menu_tick), ('onec_freshness', onec_freshness_tick),
        ('financial_validation', financial_validation_tick), ('marketing', marketing_tick), ('committee', committee_tick), ('anomalies', anomalies_tick), ('automations', automations_tick),
        ('system_health', system_health_stage),
        ('external_webhooks', external_webhooks_tick), ('external_push', external_push_tick),
    ):
        if stage == 'platform_snapshots' and os.getenv('PLATFORM_SNAPSHOTS_IN_SHARED_WORKER', 'false').lower() != 'true':
            results[stage] = {'status': 'dedicated_service'}
            continue
        if stage == 'telegram_menu' and os.getenv('TELEGRAM_POLL_IN_SHARED_WORKER', 'false').lower() != 'true':
            results[stage] = {'status': 'dedicated_service'}
            continue
        if stage in ('anomalies', 'marketplace_analytics') and any(source in errors for source in ('marketplace', 'facts_v3')):
            results[stage] = {'status': 'waiting_for_sync'}
            continue
        started = now()
        try:
            result = handler(engine)
            results[stage] = result
            observation = stage_observation(stage, result, started, now())
            # Delivery failures are tracked per tenant in the durable retry queue.
            # A poisoned event must not mark another tenant's cycle as failed.
            if observation['error_code'] and stage != 'delivery':
                errors[stage] = observation['error_code']
        except Exception as error:
            errors[stage] = error_code(error)
            observation = stage_observation(stage, {}, started, now(), errors[stage])
        stages[stage] = observation
    try:
        finish_cycle(engine, cycles, not errors, error=next(iter(errors.values()), None),
                     tenant_summaries=results.get('delivery', {}).get('tenants', {}), stages=stages)
    except Exception as error:
        errors['heartbeat_finish'] = error_code(error)
    return {**{stage: results.get(stage, {}) for stage in (
        'scheduler', 'delivery', 'digests', 'sales_signals', 'forecast_quality', 'personal_delivery',
        'automatic_capture', 'marketplace', 'workspace_signals', 'discovery', 'lifecycle', 'autopilot', 'mp_actions', 'mp_catalog',
        'telegram_reports', 'telegram_menu', 'onec_freshness', 'financial_validation', 'facts_v3', 'marketplace_analytics', 'platform_snapshots', 'report_schedules', 'anomalies', 'automations', 'marketing', 'committee', 'system_health', 'external_webhooks', 'external_push')}, 'errors': errors}
