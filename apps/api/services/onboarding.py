"""Observed local configuration plus human evidence, never a production certification."""
from datetime import timezone
from sqlalchemy import select
from ..models import SKU, now
from ..workspace_models import Employee, ProductLink, SalesDay, Supplier, PurchaseOrder, Receipt
from ..calendar_models import BusinessCalendar
from ..norm_models import TaskTimeNorm
from ..approval_policy_models import ApprovalPolicy
from ..analytics_models import DataSourceFreshness
from ..onboarding_models import OnboardingConfirmation
from ..services.operations import sku_required_systems

ROLES={'head','product_manager','analyst','buyer','logistician','designer','marketplace_manager','finance'}
MANUAL = {
    'process_raci': ('Процессы и RACI', 'Утверждённая BPMN-карта, владельцы шагов и совмещения ролей'),
    'business_thresholds': ('Бизнес-пороги', 'Проверенные командой коридоры цен, маржа, ДРР, сроки и нормативы'),
    'food_scope': ('Продуктовые требования', 'Какие SKU требуют пищевых сведений, маркировки и документов; основание классификации'),
    'golden_validation': ('Эталонные данные', 'Ручная сверка закрытого периода и остатков с эталонными данными'),
    'training': ('Обучение команды', 'Кто прошёл обучение и где находится рабочий регламент'),
    'deployment_backup': ('Размещение и восстановление', 'Выбранная инфраструктура и протокол проверки восстановления резервной копии'),
    'data_governance': ('Права и обработка данных', 'Согласованные владельцы, доступы и правила работы с данными'),
    'external_inventory': ('Инвентаризация внешних систем', 'Кабинеты и системы, необходимые для заключительного этапа интеграций; без секретов'),
    **{'uat_'+role: ('Приёмка: '+title, 'Протокол бизнес-сценариев роли с результатами проверки') for role,title in
       [('head','руководитель'),('product_manager','продакт-менеджер'),('analyst','аналитик'),('buyer','закупщик'),
        ('logistician','логист'),('designer','дизайнер'),('marketplace_manager','менеджер площадок'),('finance','финансист')]},
}


OWNERS={'owner':'head','role_coverage':'head','catalog':'product_manager','links':'marketplace_manager',
        'calendar':'head','approvals':'head','norms':'head','freshness':'admin',
        'process_raci':'head','business_thresholds':'finance','food_scope':'product_manager',
        'golden_validation':'finance','training':'head','deployment_backup':'admin',
        'data_governance':'head','external_inventory':'admin'}


def with_owner(row):
    role=row['key'][4:] if row['key'].startswith('uat_') else OWNERS.get(row['key'],'head')
    return {**row,'owner_role':role,'next_step':row['description']}


def utc(value):
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def configuration(db,tenant):
    instant=utc(now())
    employees=db.scalars(select(Employee).where(Employee.tenant_id==tenant,Employee.active.is_(True))).all()
    linked=[row for row in employees if row.subject and not row.subject.startswith('demo:')]
    roles=set().union(*(set(row.roles) for row in linked)) if linked else set()
    skus=db.scalars(select(SKU).where(SKU.tenant_id==tenant,SKU.status=='active')).all()
    links=db.scalars(select(ProductLink).where(ProductLink.tenant_id==tenant,ProductLink.status=='confirmed')).all()
    confirmed={}
    for link in links:confirmed.setdefault(link.sku_id,set()).add(link.system)
    missing_links=sum(not sku_required_systems(sku).issubset(confirmed.get(sku.id,set())) for sku in skus)
    incomplete=sum(not sku.name.strip() or not sku.category.strip() or not sku.brand.strip() or not sku.ean for sku in skus)
    calendar=db.scalar(select(BusinessCalendar).where(BusinessCalendar.tenant_id==tenant))
    policies=db.scalars(select(ApprovalPolicy).where(ApprovalPolicy.tenant_id==tenant,ApprovalPolicy.enabled.is_(True))).all()
    required_reviewers=set().union(*(set(row.roles+row.threshold_roles) for row in policies)) if policies else set()
    unstaffed=sorted(required_reviewers-roles)
    norms=db.scalars(select(TaskTimeNorm).where(TaskTimeNorm.tenant_id==tenant,TaskTimeNorm.enabled.is_(True))).all()
    saved={row.source_key:row for row in db.scalars(select(DataSourceFreshness).where(DataSourceFreshness.tenant_id==tenant))}
    source_models={'catalog':SKU,'sales_history':SalesDay,'suppliers':Supplier,'purchase_orders':PurchaseOrder,'receipts':Receipt}
    observed=[]
    for key,model in source_models.items():
        present=db.scalar(select(model.id).where(model.tenant_id==tenant).limit(1)) is not None
        settings=saved.get(key)
        if not present and settings is None:continue
        valid=False
        if present and settings and settings.expected_interval_hours and settings.declared_as_of:
            age=(instant-utc(settings.declared_as_of)).total_seconds()
            valid=0<=age<=settings.expected_interval_hours*3600
        observed.append(valid)
    def item(key,title,description,state,**counts):
        return {'key':key,'title':title,'description':description,'state':state,'basis':'persisted_local_configuration','counts':counts}
    return [
        item('owner','Ответственный за организацию','Активный профиль руководителя/администратора с недемонстрационным ID входа. Реальный вход SSO отдельно проверяется на приёмке.',
             'ready' if roles&{'head','admin'} else 'missing',linked_profiles=len(linked)),
        item('role_coverage','Назначение восьми рабочих ролей','По активным связанным профилям; демонстрационные роли сессии не считаются сотрудниками.',
             'ready' if not ROLES-roles else 'incomplete' if linked else 'missing',covered_roles=len(ROLES&roles),required_roles=len(ROLES),missing_roles=sorted(ROLES-roles)),
        item('catalog','Активные товары','Для активных SKU заполнены название, категория, бренд и EAN. Это полнота полей, а не проверка маркировки или юридических требований.',
             'ready' if skus and not incomplete else 'incomplete' if skus else 'missing',active_skus=len(skus),incomplete_skus=incomplete),
        item('links','Связи активных SKU','Сохранённые подтверждённые вручную связи с 1С и площадками из каналов SKU. Внешние идентификаторы не проверены API.',
             'ready' if skus and not missing_links else 'incomplete' if skus else 'missing',active_skus=len(skus),skus_missing_links=missing_links),
        item('calendar','Рабочий календарь','Календарь сохранён организацией. Корректность расписания и исключений подтверждается командой.',
             'ready' if calendar else 'missing',saved_version=calendar.version if calendar else 0),
        item('approvals','Политики согласования','Есть включённые политики и активные связанные сотрудники для согласующих ролей. Выбор бизнес-порогов подтверждается отдельно.',
             'ready' if policies and not unstaffed else 'incomplete' if policies else 'missing',enabled_policies=len(policies),unstaffed_roles=unstaffed),
        item('norms','Нормативы трудозатрат','Сохранён хотя бы один действующий норматив команды. Полное покрытие типов работ проверяется на приёмке; экономия часов не измерена.',
             'ready' if norms else 'missing',enabled_norms=len(norms)),
        item('freshness','Свежесть операционных источников','Для имеющихся нефинансовых источников задан период обновления и актуальная ручная отметка. Это декларация команды, а не проверка внешнего API.',
             'ready' if observed and all(observed) else 'incomplete' if observed else 'missing',checked_sources=len(observed),current_declarations=sum(observed)),
    ]


def confirmation(row,key,instant,details=False):
    expired=bool(row and row.status=='confirmed' and row.expires_on and row.expires_on<instant.date())
    state='confirmed' if row and row.status=='confirmed' and not expired else 'expired' if expired else row.status if row else 'pending'
    result={'key':key,'title':MANUAL[key][0],'description':MANUAL[key][1],'status':state,
        'recorded_status':row.status if row else 'pending','version':row.version if row else 0,
        'observed_on':row.observed_on if row else None,'expires_on':row.expires_on if row else None,
        'basis':'human_recorded_evidence','automatically_verified':False}
    if details:
        result.update(source_note=row.source_note if row else '',evidence_note=row.evidence_note if row else '',actor=row.actor if row else None)
    return result


def report(db,tenant,demo,details=False):
    instant=utc(now())
    computed=[with_owner(row) for row in configuration(db,tenant)]
    saved={row.key:row for row in db.scalars(select(OnboardingConfirmation).where(OnboardingConfirmation.tenant_id==tenant))}
    manual=[with_owner(confirmation(saved.get(key),key,instant,details)) for key in MANUAL]
    remaining=sum(row['state']!='ready' for row in computed)+sum(row['status']!='confirmed' for row in manual)
    return {'as_of':instant,'demo_session':demo,'configuration':computed,'confirmations':manual,
        'summary':{'configuration_ready':sum(row['state']=='ready' for row in computed),'configuration_total':len(computed),
            'human_confirmed':sum(row['status']=='confirmed' for row in manual),'human_total':len(manual),
            'remaining':remaining,'local_checklist_complete':remaining==0},'production_ready':False,
        'external_systems_verified':False,'external_writes':0,
        'scope':'tenant_local_configuration_and_manual_business_evidence'}
