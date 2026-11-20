"""Typed inputs and separate private/public outputs for PP2."""
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from .attention_rules import AttentionSignal
from .supplier_selection_projection import SelectionComparison

from pydantic import PrivateAttr, Field, StrictInt, StringConstraints, model_validator

from .supplier_research_contracts import Identity, Key, Strict

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
Units = Annotated[StrictInt, Field(ge=1, le=1_000_000_000)]
Money = Annotated[Decimal, Field(ge=0, le=1_000_000_000_000, decimal_places=6)]
Percent = Annotated[Decimal, Field(ge=0, le=100, decimal_places=4)]
Currency = Literal[
    'AED', 'AFN', 'ALL', 'AMD', 'AOA', 'ARS', 'AUD', 'AWG', 'AZN', 'BAM', 'BBD', 'BDT',
    'BHD', 'BIF', 'BMD', 'BND', 'BOB', 'BOV', 'BRL', 'BSD', 'BTN', 'BWP', 'BYN', 'BZD',
    'CAD', 'CDF', 'CHE', 'CHF', 'CHW', 'CLF', 'CLP', 'CNY', 'COP', 'COU', 'CRC', 'CUP',
    'CVE', 'CZK', 'DJF', 'DKK', 'DOP', 'DZD', 'EGP', 'ERN', 'ETB', 'EUR', 'FJD', 'FKP',
    'GBP', 'GEL', 'GHS', 'GIP', 'GMD', 'GNF', 'GTQ', 'GYD', 'HKD', 'HNL', 'HTG', 'HUF',
    'IDR', 'ILS', 'INR', 'IQD', 'IRR', 'ISK', 'JMD', 'JOD', 'JPY', 'KES', 'KGS', 'KHR',
    'KMF', 'KPW', 'KRW', 'KWD', 'KYD', 'KZT', 'LAK', 'LBP', 'LKR', 'LRD', 'LSL', 'LYD',
    'MAD', 'MDL', 'MGA', 'MKD', 'MMK', 'MNT', 'MOP', 'MRU', 'MUR', 'MVR', 'MWK', 'MXN',
    'MXV', 'MYR', 'MZN', 'NAD', 'NGN', 'NIO', 'NOK', 'NPR', 'NZD', 'OMR', 'PAB', 'PEN',
    'PGK', 'PHP', 'PKR', 'PLN', 'PYG', 'QAR', 'RON', 'RSD', 'RUB', 'RWF', 'SAR', 'SBD',
    'SCR', 'SDG', 'SEK', 'SGD', 'SHP', 'SLE', 'SOS', 'SRD', 'SSP', 'STN', 'SVC', 'SYP',
    'SZL', 'THB', 'TJS', 'TMT', 'TND', 'TOP', 'TRY', 'TTD', 'TWD', 'TZS', 'UAH', 'UGX',
    'USD', 'USN', 'UYI', 'UYU', 'UYW', 'UZS', 'VED', 'VES', 'VND', 'VUV', 'WST', 'XAD',
    'XAF', 'XAG', 'XAU', 'XBA', 'XBB', 'XBC', 'XBD', 'XCD', 'XCG', 'XDR', 'XOF', 'XPD',
    'XPF', 'XPT', 'XSU', 'XTS', 'XUA', 'XXX', 'YER', 'ZAR', 'ZMW', 'ZWG',
]
LETTER_TASK = 'supplier_rfq_draft'
QUOTE_TASK = 'supplier_quote_extract'
AI_TASKS = frozenset({LETTER_TASK, QUOTE_TASK})
RfqStatus = Literal['draft', 'sent', 'answered', 'closed', 'cancelled']
OfferStatus = Literal['draft', 'confirmed', 'superseded']
EventKind = Literal['outgoing', 'incoming', 'close', 'cancel']
VAT = Literal['net', 'gross']


class SupplierOfferCommand(Strict):
    expected_version: int = Field(ge=1)


class SupplierQuoteTarget(Strict):
    units: Units
    packing: Text
    delivery_point: Text
    vat: VAT


class SupplierRFQInput(Strict):
    request_key: Key
    expected_revision: int = Field(ge=1)
    shortlist_id: Identity
    candidate_id: Identity
    brief_id: Identity
    sample_units: Units | None = None
    deadline: date
    target: SupplierQuoteTarget


class SupplierRFQEventInput(SupplierOfferCommand):
    request_key: Key
    kind: EventKind
    occurred_at: datetime
    party: Annotated[Text, Field(max_length=250)] | None = None
    channel: Annotated[Text, Field(max_length=80)] | None = None
    note: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1500)] | None = None
    offer_id: Identity | None = None
    letter_hash: Annotated[str, StringConstraints(pattern=r'^[a-f0-9]{64}$')] | None = None
    draft_job_id: Identity | None = None

    @model_validator(mode='after')
    def correspondence(self):
        if self.occurred_at.utcoffset() is None:
            raise ValueError('Укажите часовой пояс события')
        if self.kind in ('outgoing', 'incoming') and not (self.party and self.channel):
            raise ValueError('Укажите адресата или отправителя и канал')
        if self.offer_id and self.kind != 'incoming':
            raise ValueError('КП можно связать только с входящим событием')
        if (self.letter_hash or self.draft_job_id) and self.kind != 'outgoing':
            raise ValueError('Версия письма относится только к отправке')
        return self


class SupplierRFQEventView(Strict):
    id: str
    kind: EventKind
    occurred_at: datetime
    party: str | None
    channel: str | None
    note: str | None
    offer_id: str | None
    letter_hash: str | None
    actor: str
    event_hash: str = Field(validation_alias='request_hash')


class SupplierRFQView(Strict):
    id: str
    candidate_id: str
    candidate_name: str
    brief_id: str
    shortlist_id: str
    linked_rfq_id: str | None
    status: RfqStatus
    version: int
    deadline: date
    sample_units: int | None
    target: SupplierQuoteTarget
    subject: str
    letter: str
    letter_hash: str
    events: list[SupplierRFQEventView]


class SupplierQuoteManual(Strict):
    kind: Literal['manual']


class SupplierQuoteFragment(Strict):
    kind: Literal['fragment']
    page: int = Field(ge=1)
    line: int = Field(ge=1, le=10000)


Basis = Annotated[SupplierQuoteManual | SupplierQuoteFragment, Field(discriminator='kind')]


class Tier(Strict):
    quantity: Units | None = None
    quantity_to: Units | None = None
    open_ended: bool | None = None
    moq: Units | None = None
    multiple: Units | None = None
    unit_price: Money | None = None
    currency: Currency | None = None

    @model_validator(mode='after')
    def bounds(self):
        if self.quantity_to is not None and (self.open_ended or
                self.quantity is not None and self.quantity_to < self.quantity):
            raise ValueError('Проверьте границы тарифного уровня')
        return self


class QuoteTerms(Strict):
    tiers: list[Tier] = Field(default_factory=list, max_length=20)
    price_unit: Literal['piece', 'pack'] | None = None
    units_per_pack: Units | None = None
    packing: Text | None = None
    delivery_point: Text | None = None
    delivery_terms: Text | None = None
    payment_terms: Text | None = None
    prepayment_pct: Percent | None = None
    lead_days: Annotated[StrictInt, Field(ge=0, le=3650)] | None = None
    capacity_units: Units | None = None
    valid_until: date | None = None
    risks: Text | None = None
    basis: dict[str, Basis] = Field(default_factory=dict, max_length=200)

    def values(self):
        terms = self.model_dump(exclude={'tiers', 'basis'}, exclude_none=True)
        for index, tier in enumerate(self.tiers):
            terms.update({f'tiers.{index}.{key}': value for key, value in tier.model_dump(exclude_none=True).items()})
        return terms

    @model_validator(mode='after')
    def check_basis(self):
        if self.values().keys() != self.basis.keys():
            raise ValueError('У каждого заполненного поля КП должно быть основание')
        return self


class SupplierOfferInput(Strict):
    request_key: Key
    idea_rfq_id: Identity
    source: Text | None = None


class SupplierOfferEdit(SupplierOfferCommand):
    terms: QuoteTerms
    source: Text | None = None


class SupplierQuoteDocumentLine(SupplierQuoteFragment):
    kind: Literal['fragment'] = 'fragment'
    text: str


class SupplierQuoteDocument(Strict):
    attachment_id: str
    file_name: str
    mime_type: str
    sha256: str
    status: Literal['text', 'empty', 'limited', 'unavailable']
    lines: list[SupplierQuoteDocumentLine]
    reason: str | None = None


class SupplierQuoteCost(Strict):
    treatment: Literal['add', 'included', 'not_applicable']
    amount_rub: Money | None = None
    basis: Text

    @model_validator(mode='after')
    def explicit_amount(self):
        if (self.treatment == 'add') != (self.amount_rub is not None):
            raise ValueError('Укажите сумму отдельно начисляемой статьи')
        return self


class SupplierQuoteCosts(Strict):
    delivery: SupplierQuoteCost
    duties: SupplierQuoteCost
    taxes: SupplierQuoteCost
    certification: SupplierQuoteCost
    one_off: SupplierQuoteCost


class FinanceInputs(Strict):
    currency: Currency
    rate: Annotated[Decimal, Field(gt=0, le=1_000_000, decimal_places=8)]
    rate_on: date
    rate_source: Text
    price_includes_vat: bool
    vat_pct: Percent
    tax_basis: Text
    tax_version: Text
    costs: SupplierQuoteCosts
    # Replace only the IR23 lines whose entire cost is covered by this TCO.
    replaces_ir23: list[Literal['fulfillment', 'logistics', 'other']] = Field(default_factory=list, max_length=3)

    @model_validator(mode='after')
    def inputs(self):
        if self.currency == 'RUB' and self.rate != 1:
            raise ValueError('Для рубля курс равен 1')
        if len(set(self.replaces_ir23)) != len(self.replaces_ir23):
            raise ValueError('Статьи IR23 не должны повторяться')
        return self


class FinanceConfirm(SupplierOfferCommand):
    inputs: FinanceInputs


class SupplierOfferView(Strict):
    id: str
    idea_rfq_id: str
    revision: int
    version: int
    status: OfferStatus
    source: str | None
    terms: QuoteTerms
    document: SupplierQuoteDocument | None
    finance: FinanceInputs | None
    confirmed_by: str | None
    confirmed_at: datetime | None
    finance_by: str | None
    finance_at: datetime | None


class SupplierRFQList(Strict):
    items: list[SupplierRFQView]
    target: SupplierQuoteTarget | None
    shortlist_id: str | None
    candidates: list['SupplierRFQCandidate']
    ai_draft: bool
    ai_extract: bool


class SupplierRFQCandidate(Strict):
    id: str
    name: str


class SupplierQuoteChannelMargin(Strict):
    label: str
    margin_pct: Decimal
    gap_pp: Decimal | None = None


class SupplierQuoteEconomics(Strict):
    _tco_parts: dict[str, Decimal] = PrivateAttr(default_factory=dict)
    order_units: int | None = None
    currency: Currency | None = None
    rate: Decimal | None = None
    rate_on: date | None = None
    tax_version: str | None = None
    tco_batch: Decimal | None = None
    tco_unit: Decimal | None = None
    ir23_unit: Decimal | None = None
    delta_unit: Decimal | None = None
    margin_pct: Decimal | None = None
    min_margin_pct: Decimal | None = None
    margin_goal_reason: str | None = None
    margin_gap_pp: Decimal | None = None
    channel_margins: list[SupplierQuoteChannelMargin] = Field(default_factory=list)
    reasons: list[str] = Field(default_factory=list)


class ComparableCandidate(Strict):
    _offer_id: str | None = PrivateAttr(default=None)
    attention: AttentionSignal | None = None
    selection: SelectionComparison | None = None
    candidate_id: str
    name: str
    status: Literal['missing', 'draft', 'confirmed', 'finance_confirmed']
    offer_revision: int | None = None
    valid_until: date | None = None
    lead_days: int | None = None
    capacity_units: int | None = None
    moq_units: int | None = None
    payment_terms: str | None = None
    prepayment_pct: Percent | None = None
    risks: str | None = None
    economics: SupplierQuoteEconomics | None = None
    reason: str | None = None


class SupplierQuoteComparison(Strict):
    brief_id: str
    market_research_ref: str | None = None
    target: SupplierQuoteTarget | None
    finance_visible: bool
    candidates: list[ComparableCandidate]


class SupplierOfferAIInput(SupplierOfferCommand):
    request_key: Key


class SupplierOfferAIStart(Strict):
    enabled: bool
    job_id: str | None = None


class LetterDraft(Strict):
    subject: Annotated[Text, Field(max_length=500)]
    body: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=10000)]
    requirements: list[Literal['sample', 'series', 'packing', 'documents', 'deadline', 'delivery', 'quote_structure']]
    missing: list[Text] = Field(default_factory=list, max_length=20)


class QuoteDraft(Strict):
    terms: QuoteTerms
    missing: list[Text] = Field(default_factory=list, max_length=20)
    conflicts: list[Text] = Field(default_factory=list, max_length=20)


class SupplierOfferAIResult(Strict):
    status: Literal['queued', 'running', 'done', 'failed', 'cancelled']
    letter: LetterDraft | None = None
    quote: QuoteDraft | None = None
    error: str | None = None
