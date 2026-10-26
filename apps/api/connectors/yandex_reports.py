"""Durable generation/poll/download of Yandex JSON reports.

Sales come from monthly realization sheets, including returns of older orders.
The operational orders report is not a sales ledger. Service costs are loaded
separately by service date; transfers to the bank are not product revenue.
"""
import re
from datetime import date

from .http import ResponseError
from .yandex_market import business_id, download_report, method, result

SALES_FIELDS = (
    'orderId', 'offerName', 'yourSku', 'shopSku', 'deliveredCount', 'returnedCount',
    'deliveryDate', 'returnWarehouseOrScAcceptDate', 'priceWithVatAndAllDiscounts',
    'deliveredPriceSumWithVatAndDiscounts', 'returnPriceSumWithVatAndDiscounts',
    'priceWithVatAndNoDiscount', 'deliveredPriceSumWithVatAndNoDiscounts',
    'returnPriceSumWithVatAndNoDiscounts', 'shopMarketplaceDiscount',
    'spasiboDiscount', 'yandexPlusDiscount',
)
REPORTS = {'finance': 'united-marketplace-services', 'funnel': 'key-indicators', 'payments': 'united-netting'}
REPORT_FIELDS = {
    'funnel': ('period','shows','toCartConversion','toOrderConversion','ordersDelivered','gmv','orderItemsDelivered',
               'servicesWithoutPromotion','promotionServices','fee','logisticServices','warehouseServices','boost','promotionWithShows'),
    'payments': ('businessId','model','partnerId','transactionDate','transactionId','orderId','shopSku','transactionSum',
                 'transactionType','transactionSource','paymentStatus','bankOrderDate','bankOrderId','bankSum','offerOrServiceName'),
    'ads': ('date','saleCampaignId','saleCampaignName','offerId','shopSku','offerName','shows','showsWithFee','clicks',
            'clicksVendorWithFee','orderedCount','orderItemsWithFee','orderItemsDeliveredWithFee','orderedAmount',
            'ordersGvmDeliveredWithFee','cost','realCost','billedAmount','deductedBonuses','costRevenueRatio'),
}


def plan(since, until, campaigns):
    month = since.replace(day=1)
    periods = []
    while month <= until:
        periods.extend({'campaign': campaign, 'year': month.year, 'month': month.month} for campaign in campaigns)
        month = date(month.year+month.month//12, month.month%12+1, 1)
    return periods


async def fetch_report(client, kind, since, until, checkpoint):
    index = checkpoint.get('report_index', 0)
    batches = plan(since, until, checkpoint['campaigns']) if kind == 'sales' else (
        [{'aggregation': 'WEEK'}, {'aggregation': 'MONTH'}] if kind == 'funnel' else
        [{'resource': 'shows-boost'}, {'resource': 'boost-consolidated'}] if kind == 'ads' else [None])
    if not isinstance(index, int) or not 0 <= index < len(batches): raise ResponseError('invalid_yandex_report_checkpoint')
    batch = batches[index]
    report_id = checkpoint.get('report_id')
    if report_id is None:
        resource = 'goods-realization' if kind == 'sales' else batch['resource'] if kind == 'ads' else REPORTS[kind]
        body = {'campaignId': batch['campaign']['id'], 'year': batch['year'], 'month': batch['month']} if kind == 'sales' else {
            'businessId': business_id(), 'dateFrom': str(since), 'dateTo': str(until)}
        if kind == 'funnel': body = {'businessId': business_id(), 'detalizationLevel': batch['aggregation']}
        if kind == 'ads' and resource == 'shows-boost': body['attributionType'] = 'CLICKS'
        data = result(await client.request(method(kind, f'/v2/reports/{resource}/generate'), body,
            params={'format': 'JSON', **({'language': 'EN'} if kind in ('sales','finance','payments') else {}),
                    **({'sourceType': 'SELLER'} if kind == 'ads' else {})}))
        report_id = data.get('reportId')
        if not isinstance(report_id, str) or not re.fullmatch(r'[a-zA-Z0-9_-]{1,200}', report_id):
            raise ResponseError('invalid_yandex_report_id')
        return [], {**checkpoint, 'report_id': report_id, 'report_index': index, 'poll': 0}, False
    if not isinstance(report_id, str) or not re.fullmatch(r'[a-zA-Z0-9_-]{1,200}', report_id):
        raise ResponseError('invalid_yandex_report_id')
    data = result(await client.request(method('report_status', '/v2/reports/info/'+report_id, 'GET')))
    status = data.get('status')
    if status in ('PENDING', 'PROCESSING'):
        polls = checkpoint.get('poll', 0)+1
        if polls > 360: raise ResponseError('yandex_report_generation_timeout')
        return [], {**checkpoint, 'poll': polls}, False
    if data.get('subStatus') == 'NO_DATA':
        marker = {'_sheet': 'report_unavailable', **({'_campaign_id': batch['campaign']['id'], '_model': batch['campaign']['model'],
                  '_report_month': f"{batch['year']:04d}-{batch['month']:02d}"} if kind == 'sales' else {'dateFrom': str(since), 'dateTo': str(until), **(batch or {})})}
        next_page = {key: value for key, value in checkpoint.items() if key not in ('report_id', 'poll')}
        next_page['report_index'] = index+1
        return [marker], next_page, index+1 == len(batches)
    if status != 'DONE' or not isinstance(data.get('file'), str): raise ResponseError('yandex_report_generation_failed')
    tables = await download_report(data['file'])
    values = []
    if kind == 'sales':
        if not {'delivered', 'returned'} <= tables.keys(): raise ResponseError('yandex_realization_sheets_missing')
        values.append({'_sheet': 'report_available', '_campaign_id': batch['campaign']['id'], '_model': batch['campaign']['model'],
                       '_report_month': f"{batch['year']:04d}-{batch['month']:02d}"})
        for sheet in ('delivered', 'returned'):
            for raw in tables[sheet]:
                values.append({**{key: raw[key] for key in SALES_FIELDS if key in raw}, '_sheet': sheet,
                    '_campaign_id': batch['campaign']['id'], '_model': batch['campaign']['model'],
                    '_report_month': f"{batch['year']:04d}-{batch['month']:02d}"})
    elif kind == 'finance':
        for sheet, records in tables.items():
            for raw in records:
                if raw.get('businessId') != business_id(): raise ResponseError('yandex_business_changed')
                # These reports carry our business details; no buyer attributes
                # or arbitrary future report columns enter persisted pages.
                keep = ('businessId', 'placementModel', 'partnerId', 'orderId', 'shopSku', 'offerName',
                        'serviceName', 'serviceDateTime', 'serviceDate', 'servicePrice', 'totalAmount', 'recordType')
                values.append({**{key: raw[key] for key in keep if key in raw}, '_sheet': sheet})
    else:
        expected = (('business_shows_boost_consolidated_campaigns','business_shows_boost_consolidated_offers') if batch['resource'] == 'shows-boost' else ('business_boost_consolidated',)) if kind == 'ads' else {'funnel': ('key_indicators_full',), 'payments': ('transaction_date',)}[kind]
        if not set(expected) <= tables.keys(): raise ResponseError('yandex_report_sheets_missing')
        extra = {'_aggregation': batch['aggregation']} if kind == 'funnel' else {'_report_type': batch['resource']} if kind == 'ads' else {}
        values.append({'_sheet': 'report_available', **extra})
        for sheet in expected:
            for raw in tables[sheet]:
                if kind == 'payments' and raw.get('businessId') != business_id(): raise ResponseError('yandex_business_changed')
                values.append({**{key: raw[key] for key in REPORT_FIELDS[kind] if key in raw}, '_sheet': sheet, **extra})
    next_page = {key: value for key, value in checkpoint.items() if key not in ('report_id', 'poll')}
    next_page['report_index'] = index+1
    return values, next_page, index+1 == len(batches)
