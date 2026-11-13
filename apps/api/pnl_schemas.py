"""Explicit monthly P&L choices; no assumed tax rates or automatic cash recognition."""
from decimal import Decimal
from datetime import date
from typing import Literal
from pydantic import BaseModel,ConfigDict,Field,StrictBool,StrictInt,field_validator,model_validator


class Input(BaseModel):
    model_config=ConfigDict(extra='forbid')


class PnlSettings(Input):
    recognition_basis:Literal['accrual']='accrual'
    tax_regime:str=Field(default='',max_length=200)
    vat_status:Literal['unknown','payer','not_payer']='unknown'
    tax_rate:Decimal|None=Field(default=None,ge=0,le=100,max_digits=8,decimal_places=4)
    vat_rate:Decimal|None=Field(default=None,ge=0,le=100,max_digits=8,decimal_places=4)
    tax_effective_from:date|None=None
    business_expenses_confirmed:StrictBool=False
    delivery_treatment:Literal['unconfirmed','journal_opex','included_in_cogs']='unconfirmed'
    self_buyouts:Literal['unconfirmed','as_source','manual_adjusted']='unconfirmed'
    accounting_note:str=Field(default='',max_length=1000)

    @field_validator('tax_regime','accounting_note')
    @classmethod
    def trimmed(cls,value):return value.strip()

    @field_validator('tax_rate','vat_rate',mode='before')
    @classmethod
    def exact_rate(cls,value):
        if isinstance(value,(float,bool)):raise ValueError('Ставку передавайте десятичной строкой')
        return value


class PnlLineInput(Input):
    code:str=Field(min_length=1,max_length=60)
    mode:Literal['auto','add','replace']='auto'
    amount:Decimal|None=Field(default=None,max_digits=18,decimal_places=2)
    source_note:str=Field(default='',max_length=1000)
    verified:StrictBool=False
    source_proof:str|None=Field(default=None,pattern=r'^[a-f0-9]{64}$')
    allocation:dict[str,Decimal]|None=Field(default=None,max_length=20)

    @field_validator('amount',mode='before')
    @classmethod
    def exact(cls,value):
        if isinstance(value,(float,bool)):raise ValueError('Сумму передавайте точной десятичной строкой')
        return value

    @field_validator('allocation',mode='before')
    @classmethod
    def exact_parts(cls,value):
        if isinstance(value,dict) and any(isinstance(v,(float,bool)) for v in value.values()):raise ValueError('Суммы по площадкам передавайте точными десятичными строками')
        return value

    @field_validator('allocation')
    @classmethod
    def cents(cls,value):
        if value is not None and any(v.as_tuple().exponent<-2 or abs(v)>=Decimal('1e16') for v in value.values()):raise ValueError('Сумма по площадке — до копеек')
        return value or None

    @field_validator('source_note')
    @classmethod
    def trimmed(cls,value):return value.strip()

    @model_validator(mode='after')
    def manual(self):
        if self.mode=='auto' and self.amount is not None:raise ValueError('В автоматическом режиме ручная сумма не нужна')
        if self.mode!='auto' and (self.amount is None or len(self.source_note)<3):raise ValueError('Укажите сумму и документ либо основание ручного ввода')
        if self.allocation is not None:
            if self.mode=='auto':raise ValueError('Распределение по площадкам задаётся только для ручной суммы')
            if sum(self.allocation.values(),Decimal(0))!=self.amount:raise ValueError('Сумма по площадкам должна совпадать с ручной суммой')
        return self


class PnlArticleCreate(Input):
    name:str=Field(min_length=1,max_length=160)
    parent_code:str=Field(min_length=1,max_length=60)

    @field_validator('name')
    @classmethod
    def article_name(cls,value):
        value=value.strip()
        if not value:raise ValueError('Укажите название статьи')
        return value


class PnlArticleUpdate(Input):
    version:StrictInt=Field(ge=1)
    name:str=Field(min_length=1,max_length=160)
    active:StrictBool
    _trim_name=field_validator('name')(PnlArticleCreate.article_name.__func__)


class PnlCustomInput(Input):
    article_id:str=Field(min_length=1,max_length=60)
    catalog_version:StrictInt=Field(ge=1)
    effect:Literal['additional','detail']
    amount:Decimal|None=Field(default=None,max_digits=18,decimal_places=2)
    source_note:str=Field(default='',max_length=1000)
    verified:StrictBool=False
    source_proof:str|None=Field(default=None,pattern=r'^[a-f0-9]{64}$')
    _exact=field_validator('amount',mode='before')(PnlLineInput.exact.__func__)
    _trim_note=field_validator('source_note')(PnlLineInput.trimmed.__func__)

    @model_validator(mode='after')
    def confirmed(self):
        if self.verified and (self.amount is None or len(self.source_note)<3 or not self.source_proof):
            raise ValueError('Для проверки нужны сумма, основание и актуальная версия источника')
        return self


class PnlSave(Input):
    version:StrictInt=Field(ge=0)
    source_hash:str=Field(pattern=r'^[a-f0-9]{64}$')
    settings:PnlSettings
    lines:list[PnlLineInput]=Field(default_factory=list,max_length=130)
    custom_articles:list[PnlCustomInput]|None=Field(default=None,max_length=100)

    @model_validator(mode='after')
    def unique(self):
        if len({row.code for row in self.lines})!=len(self.lines):raise ValueError('Статья повторяется в форме')
        if self.custom_articles is not None and len({r.article_id for r in self.custom_articles})!=len(self.custom_articles):raise ValueError('Собственная статья повторяется в месяце')
        return self


class PnlTransition(Input):
    version:StrictInt=Field(ge=1)
    source_hash:str=Field(pattern=r'^[a-f0-9]{64}$')
    reason:str=Field(min_length=3,max_length=1000)

    @field_validator('reason')
    @classmethod
    def reason_text(cls,value):
        value=value.strip()
        if len(value)<3:raise ValueError('Укажите причину')
        return value


class PnlBudgetLine(Input):
    code:str=Field(min_length=1,max_length=60)
    amount:Decimal=Field(max_digits=18,decimal_places=2)
    _exact=field_validator('amount',mode='before')(PnlLineInput.exact.__func__)


class PnlBudgetSave(Input):
    budget_version:StrictInt=Field(ge=0)
    lines:list[PnlBudgetLine]=Field(default_factory=list,max_length=160)

    @model_validator(mode='after')
    def unique(self):
        if len({row.code for row in self.lines})!=len(self.lines):raise ValueError('Статья плана повторяется')
        return self


class PnlBudgetApprove(Input):
    budget_version:StrictInt=Field(ge=1)
    reason:str=Field(min_length=3,max_length=1000)
    _trim=field_validator('reason')(PnlTransition.reason_text.__func__)


class PnlForecastSave(Input):
    version:StrictInt=Field(ge=0)
    source_proof:str=Field(pattern=r'^[a-f0-9]{64}$')
    lines:list[PnlBudgetLine]=Field(default_factory=list,max_length=160)
    reason:str=Field(min_length=3,max_length=1000)
    _trim=field_validator('reason')(PnlTransition.reason_text.__func__)

    @model_validator(mode='after')
    def unique(self):
        if len({row.code for row in self.lines})!=len(self.lines):raise ValueError('Статья прогноза повторяется')
        return self


class PnlImportPreview(Input):
    file_name:str=Field(default='',max_length=200)
    content_base64:str|None=Field(default=None,min_length=1,max_length=14*1024*1024)
    source_import_id:str|None=Field(default=None,min_length=1,max_length=100)
    target:Literal['manual','budget']='manual'

    @model_validator(mode='after')
    def source(self):
        if self.source_import_id:
            if self.target!='budget' or self.content_base64 or self.file_name:raise ValueError('Сохранённый план доступен только как бюджет продаж')
        elif not self.file_name or not self.content_base64:raise ValueError('Выберите файл или сохранённый план')
        return self
