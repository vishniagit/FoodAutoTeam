"""Retain published component names when the remaining models are unambiguous."""

SCHEMA_PREFIX = '#/components/schemas/'
COMPONENT_NAMES = {
    'ArchiveInput': 'apps__api__domains__knowledge__ArchiveInput',
    'Assignment': 'apps__api__domains__process_raci__Assignment',
    'AutomationInput': 'apps__api__domains__platform_v3__automations__AutomationInput',
    'BatchInput': 'apps__api__domains__suppliers_parameters__BatchInput',
    'CandidateInput': 'apps__api__domains__discovery__CandidateInput',
    'Condition': 'apps__api__domains__platform_v3__automations__Condition',
    'DecisionInput': 'apps__api__domains__approvals__DecisionInput',
    'DocumentInput': 'apps__api__domains__product_documents__DocumentInput',
    'EventInput': 'apps__api__services__sales_decisions__EventInput',
    'FileInput': 'apps__api__domains__product_documents__FileInput',
    'FloorInput': 'apps__api__domains__platform_v3__price_rules__FloorInput',
    'FreshnessInput': 'apps__api__domains__warehouse_stock__FreshnessInput',
    'ImportInput': 'apps__api__domains__calculation_center__ImportInput',
    'Mapping': 'apps__api__domains__process_maps__Mapping',
    'Observation': 'Observation-Output',
    'Patch': 'apps__api__domains__finance_sources__Patch',
    'Period': 'Period-Output',
    'ProductPage': 'apps__api__domains__platform_v3__product_schemas__ProductPage',
    'ReadInput': 'apps__api__services__notification_inbox__ReadInput',
    'ReceiptInput': 'apps__api__domains__supply__ReceiptInput',
    'RecordInput': 'apps__api__domains__supply_risk__RecordInput',
    'Review': 'apps__api__domains__platform_v3__fulfillment__Review',
    'StepInput': 'apps__api__services__processes_v2__StepInput',
    'Stock': 'Stock-Output',
    'StreamInput': 'apps__api__domains__streams__StreamInput',
    'TemplateInput': 'apps__api__domains__platform_v3__ops_schemas__TemplateInput',
    'TemplateUpdate': 'apps__api__domains__platform_v3__ops_schemas__TemplateUpdate',
}


def keep_component_names(schema):
    components = schema.get('components', {}).get('schemas', {})
    aliases = {name: published for name, published in COMPONENT_NAMES.items()
               if name in components and published not in components}
    for name, published in aliases.items():
        components[published] = components.pop(name)

    def update_refs(value):
        if isinstance(value, dict):
            ref = value.get('$ref', '')
            if ref.startswith(SCHEMA_PREFIX) and ref[len(SCHEMA_PREFIX):] in aliases:
                value['$ref'] = SCHEMA_PREFIX + aliases[ref[len(SCHEMA_PREFIX):]]
            for item in value.values():
                update_refs(item)
        elif isinstance(value, list):
            for item in value:
                update_refs(item)

    update_refs(schema)
    if aliases:
        schema['components']['schemas'] = dict(sorted(components.items()))
    return schema
