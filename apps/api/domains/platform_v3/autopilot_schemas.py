"""P13c contracts reuse the exact core configuration and P7 action schemas."""
from ...services.attention_rules import AttentionSignal
from ...services.price_economics import RateOrigin
from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from pydantic import Field, StrictBool, StrictInt, field_validator, model_validator
from ...autopilot_schemas import Strict, Settings, PolicyInput
from ..rule_config import Configure
from .actions import Action, Created


class ReplyTrigger(Strict):
    template_code: str = Field(min_length=1, max_length=100)
    kind: Literal['any', 'review', 'question'] = 'any'
    min_rating: StrictInt | None = Field(None, ge=1, le=5)
    max_rating: StrictInt | None = Field(None, ge=1, le=5)
    words: list[str] = Field(default_factory=list, max_length=50)
    stop_words: list[str] = Field(default_factory=list, max_length=50)
    media: Literal['any', 'photo', 'video', 'either', 'none'] = 'any'
    sku_ids: list[str] = Field(default_factory=list, max_length=100)
    brand: str = Field('', max_length=120)
    category: str = Field('', max_length=120)

    @field_validator('words', 'stop_words')
    @classmethod
    def validate_words(cls, values):
        values = [word.strip() for word in values]
        if any(not word or len(word) > 120 or not any(char.isalnum() for char in word) for word in values):
            raise ValueError('Укажите слова или фразы до 120 символов')
        return values

    @field_validator('sku_ids')
    @classmethod
    def validate_ids(cls, values):
        return Settings.identifiers(values)

    @model_validator(mode='after')
    def validate_rating(self):
        if (self.min_rating or 1) > (self.max_rating or 5):
            raise ValueError('Неверный диапазон оценок')
        if self.kind == 'question' and (self.min_rating is not None or self.max_rating is not None):
            raise ValueError('У вопросов нет звёзд')
        return self


class BidSettings(Strict):
    strategy: Literal['cpo', 'drr', 'position']
    campaign_ids: list[str] = Field(default_factory=list, max_length=1000)
    window_days: StrictInt = Field(7, ge=1, le=30)
    target_cpo: Decimal | None = Field(None, gt=0, le=1000000000, decimal_places=2)
    target_drr_pct: Decimal | None = Field(None, gt=0, le=100, decimal_places=2)
    position_min: StrictInt | None = Field(None, ge=1, le=1000)
    position_max: StrictInt | None = Field(None, ge=1, le=1000)
    min_bid: StrictInt = Field(ge=1, le=1000000000)
    max_bid: StrictInt = Field(ge=1, le=1000000000)
    min_views: StrictInt = Field(300, ge=1, le=100000000)
    min_clicks: StrictInt = Field(20, ge=1, le=100000000)
    reject_spend: Decimal | None = Field(None, gt=0, le=1000000000, decimal_places=2)
    daily_limit: Decimal | None = Field(None, gt=0, le=1000000000, decimal_places=2)

    @field_validator('campaign_ids')
    @classmethod
    def campaigns(cls, values):
        if any(not value.isascii() or not value.isdecimal() or value.startswith('0') or len(value) > 19
               for value in values):
            raise ValueError('Укажите числовые номера кампаний WB')
        return Settings.identifiers(values)

    @field_validator('target_cpo', 'target_drr_pct', 'reject_spend', 'daily_limit', mode='before')
    @classmethod
    def exact(cls, value):
        return Settings.exact(value)

    @model_validator(mode='after')
    def valid_strategy(self):
        if self.min_bid > self.max_bid:
            raise ValueError('Минимальная ставка выше максимальной')
        if self.strategy == 'cpo' and self.target_cpo is None:
            raise ValueError('Укажите целевую цену заказа')
        if self.strategy == 'drr' and self.target_drr_pct is None:
            raise ValueError('Укажите целевой ДРР (оценка)')
        if self.strategy == 'position' and (not self.position_min or not self.position_max or
                                             self.position_min > self.position_max):
            raise ValueError('Укажите диапазон средней рекламной позиции')
        return self


class DraftSettings(Settings):
    # Unlike the legacy API, a safety threshold must be explicitly supplied.
    max_step_pct: Decimal = Field(gt=0, le=25, max_digits=6, decimal_places=2)
    price_mode: Literal['margin', 'buyer_discount'] = 'margin'
    target_buyer_price: Decimal | None = Field(None, gt=0, max_digits=18, decimal_places=2)
    price_ceiling: Decimal | None = Field(None, gt=0, max_digits=18, decimal_places=2)
    reply_triggers: list[ReplyTrigger] = Field(default_factory=list, max_length=25)
    ads_bid: BidSettings | None = None

    @field_validator('target_buyer_price', 'price_ceiling', mode='before')
    @classmethod
    def exact_price(cls, value):
        return Settings.exact(value)


class PlatformPolicyInput(PolicyInput):
    settings: DraftSettings


class PolicySave(Strict):
    kind: Literal['price', 'promo', 'reply', 'content', 'ads_bid']
    provider: Literal['wb', 'ozon', 'ym']
    version: StrictInt = Field(ge=0)
    enabled: StrictBool
    settings: DraftSettings

    @model_validator(mode='after')
    def modes(self):
        if self.kind == 'ads_bid' and (self.provider != 'wb' or self.settings.ads_bid is None):
            raise ValueError('Укажите параметры биддера WB')
        if self.kind != 'ads_bid' and self.settings.ads_bid is not None:
            raise ValueError('Параметры биддера применяются к ставкам WB')
        if self.kind != 'reply' and self.settings.reply_triggers:
            raise ValueError('Триггеры применяются к ответам')
        mode = self.settings.price_mode
        if self.kind != 'price' and mode != 'margin':
            raise ValueError('Этот режим применяется к ценам')
        if mode == 'buyer_discount' and self.settings.target_buyer_price is None:
            raise ValueError('Укажите целевую цену покупателя')
        if self.provider == 'ym' and not (self.kind == 'promo' or
                                          self.kind == 'reply' and self.settings.reply_triggers):
            raise ValueError('Для Яндекс Маркета доступны режим акций и шаблонные ответы')
        return self


class StockSave(Configure):
    version: StrictInt = Field(ge=0, le=1000000000)


class AutopilotRule(Strict):
    id: str
    kind: str
    provider: str | None
    name: str
    enabled: bool
    version: int
    condition: str
    effect: str
    settings: dict
    last_run_at: datetime | None
    draft_count: int
    task_count: int | None = None
    legacy_mode: str | None = None


class RuleAccount(Strict):
    id: str
    provider: Literal['wb', 'ozon', 'ym']
    label: str


class Rules(Strict):
    items: list[AutopilotRule]
    can_configure: bool
    can_decide: bool
    accounts: list[RuleAccount]
    can_configure_bids: bool
    wb_campaigns: list[str]


class TrialInput(Strict):
    version: StrictInt = Field(ge=1)
    cursor: str = Field('', max_length=180)


class TrialCreate(TrialInput):
    preview_hash: str = Field(pattern=r'^[a-f0-9]{64}$')


class Candidate(Strict):
    key: str
    title: str
    kind: str
    subject: str
    before: dict | None
    after: dict | None
    eligible: bool
    reason: str | None
    explanation: str | None = None
    requires_manual_handling: bool = False
    economics_source: RateOrigin | None = None
    price_source: Literal['max_action_price'] | None = None


class Trial(Strict):
    rule_id: str
    version: int
    preview_hash: str
    items: list[Candidate]
    next_cursor: str
    external_requests: Literal[0] = 0


class Generated(Created):
    tasks_created: int = 0


class DecisionPage(Strict):
    attention_total: int
    items: list[Action]
    next_cursor: str | None


class JournalEvent(Strict):
    id: str
    action: str
    actor: str
    created_at: datetime
    deferred_until: date | None = None
    reason: str | None = None
    early_return: bool = False


class DeferDecision(Strict):
    version: StrictInt = Field(ge=1)
    until: date
    reason: str = Field(default='', max_length=2000)


class ReturnDecision(Strict):
    version: StrictInt = Field(ge=1)


class Journal(Strict):
    item: Action
    events: list[JournalEvent]
    readback: dict | None
    readback_reason: str | None


class SignalTask(Strict):
    attention: AttentionSignal | None = None
    id: str
    title: str
    source: str
    status: str
    created_at: datetime


class SignalTasks(Strict):
    attention_total: int
    items: list[SignalTask]
    next_cursor: str | None
