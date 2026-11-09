"""Exact amounts and explicitly declared recognition/payment schedules."""
from datetime import date
from decimal import Decimal
from typing import Literal
from uuid import UUID
from pydantic import BaseModel,ConfigDict,Field,field_validator,model_validator

PnlCode=Literal['company_opex','advertising','fulfillment','delivery','interest']


class Input(BaseModel):
    model_config=ConfigDict(extra='forbid',str_strip_whitespace=True)


class Exact(Input):
    amount:Decimal=Field(max_digits=18,decimal_places=2)

    @field_validator('amount',mode='before')
    @classmethod
    def exact(cls,value):
        if isinstance(value,(float,bool)):raise ValueError('Передайте сумму точной десятичной строкой')
        return value


class Allocation(Exact):
    month:str=Field(pattern=r'^(?:20\d{2}|2100)-(?:0[1-9]|1[0-2])$')


class PaymentStage(Exact):
    id:str=Field(min_length=1,max_length=60,pattern=r'^[A-Za-z0-9_-]+$')
    label:str=Field(min_length=1,max_length=150)
    due_on:date

    @model_validator(mode='after')
    def valid(self):
        if self.amount<=0:raise ValueError('Этап оплаты должен быть положительным')
        if not date(2000,1,1)<=self.due_on<=date(2100,12,31):raise ValueError('Дата оплаты должна быть в пределах 2000–2100')
        return self


class Fields(Exact):
    title:str=Field(min_length=3,max_length=200)
    counterparty:str=Field(min_length=1,max_length=300)
    currency:Literal['RUB']='RUB'
    pnl_code:PnlCode
    allocations:list[Allocation]=Field(min_length=1,max_length=120)
    payment_schedule:list[PaymentStage]=Field(default_factory=list,max_length=120)
    source_note:str=Field(min_length=3,max_length=2000)
    documents:list[str]=Field(default_factory=list,max_length=20)
    is_payroll:bool=Field(False,strict=True)
    correction_of:str|None=Field(None,min_length=1,max_length=100)

    @field_validator('documents')
    @classmethod
    def evidence(cls,values):
        if any(not 1<=len(value.strip())<=1000 for value in values):raise ValueError('Укажите короткое основание каждого документа')
        return [value.strip() for value in values]

    @model_validator(mode='after')
    def sums(self):
        if not self.amount or abs(self.amount)>Decimal('1000000000000'):raise ValueError('Укажите ненулевую сумму в поддерживаемых пределах')
        if not self.correction_of and self.amount<0:raise ValueError('Отрицательная сумма возможна только для корректировки')
        if self.is_payroll and self.pnl_code!='company_opex':raise ValueError('ФОТ относится к расходам команды')
        if len({row.month for row in self.allocations})!=len(self.allocations):raise ValueError('Месяц начисления повторяется')
        if sum((row.amount for row in self.allocations),Decimal(0))!=self.amount:raise ValueError('Начисления по месяцам должны равняться сумме заявки')
        if any(row.amount*self.amount<=0 for row in self.allocations):raise ValueError('Все месячные суммы должны иметь знак суммы документа')
        if len({row.id for row in self.payment_schedule})!=len(self.payment_schedule):raise ValueError('Этап оплаты повторяется')
        if self.correction_of and self.payment_schedule:raise ValueError('Оплаты корректировки учитываются в исходной заявке')
        if self.payment_schedule and sum((row.amount for row in self.payment_schedule),Decimal(0))!=self.amount:
            raise ValueError('График оплаты должен равняться сумме заявки')
        return self


class Create(Fields):
    request_key:UUID


class Edit(Create):
    version:int=Field(ge=1,strict=True)


class Action(Input):
    version:int=Field(ge=1,strict=True)
    request_key:UUID


class ReasonAction(Action):
    reason:str=Field(min_length=3,max_length=2000)


class Payment(ReasonAction,Exact):
    cash_entry_id:str=Field(min_length=1,max_length=100)
    cash_version:int=Field(ge=1,strict=True)
    stage_id:str|None=Field(None,min_length=1,max_length=60)

    @model_validator(mode='after')
    def positive(self):
        if self.amount<=0:raise ValueError('Распределяемая оплата должна быть положительной')
        return self
