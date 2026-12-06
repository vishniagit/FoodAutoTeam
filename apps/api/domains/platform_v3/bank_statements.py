"""Bank account directory and private import routes."""
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from ...security import db_session, require
from ...services import bank_statement_reader, bank_statements, platform_finance_input
from ..cash_ledger import commit
from .ops_common import PrivateUploadRoute, private_response, whole_assortment


router = APIRouter(tags=['platform-bank-statements'], route_class=PrivateUploadRoute,
                   dependencies=[Depends(private_response), Depends(whole_assortment)])


class BankInput(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)


class BankAccountWrite(BankInput):
    name: str = Field(min_length=1, max_length=120)
    bank_name: str = Field(min_length=1, max_length=120)
    number: str | None = Field(default=None, pattern=r'^[0-9]{20}$')
    bank_bic: str = Field(pattern=r'^[0-9]{9}$')
    currency: str = Field(default='RUB', pattern=r'^[A-Z]{3}$')
    is_primary: bool = False


class BankAccountEdit(BankAccountWrite):
    version: int = Field(ge=1, strict=True)


class BankAccountOut(BaseModel):
    code: str
    name: str
    bank_name: str
    number: str | None
    bic: str
    currency: str
    is_primary: bool
    version: int
    statement_through: date | None


class BankAccountList(BaseModel):
    items: list[BankAccountOut]


class BankStatementFile(BankInput):
    content: str = Field(min_length=1, max_length=7_000_000)


class BankStatementRow(BaseModel):
    line: int
    status: Literal['new', 'existing', 'unclear']
    day: date | None = None
    amount: str | None = None
    direction: Literal['in', 'out'] | None = None
    account: str | None = None
    counterparty: str | None = None
    counter_account: str | None = None
    number: str | None = None
    provider: Literal['wb', 'ozon', 'ym'] | None = None
    reason: str | None = None


class BankStatementPreview(BaseModel):
    id: str
    version: int
    applied: bool
    new: int
    existing: int
    unclear: int
    rows: list[BankStatementRow]


class BankStatementApply(BankInput):
    version: int = Field(ge=1, strict=True)


class BankStatementResult(BaseModel):
    created: int
    existing: int
    unclear: int
    matched: int
    unchanged: bool


@router.get('/finance/bank-accounts', response_model=BankAccountList)
def bank_accounts(user=Depends(require('finance.read')), db=Depends(db_session)):
    return {'items': bank_statements.accounts(db, user)}


@router.post('/finance/bank-accounts', response_model=BankAccountOut, status_code=201)
def create_bank_account(body: BankAccountWrite, user=Depends(require('finance.write')), db=Depends(db_session)):
    result = bank_statements.save_account(db, user, body)
    commit(db)
    return result


@router.patch('/finance/bank-accounts/{code}', response_model=BankAccountOut)
def edit_bank_account(code: str, body: BankAccountEdit, user=Depends(require('finance.write')), db=Depends(db_session)):
    result = bank_statements.save_account(db, user, body, code)
    commit(db)
    return result


@router.post('/finance/bank-statements/preview', response_model=BankStatementPreview)
def preview_bank_statement(body: BankStatementFile, user=Depends(require('finance.write')), db=Depends(db_session)):
    raw = platform_finance_input.decode_file(body.content)
    try:
        operations, issues, sections = bank_statement_reader.read(raw)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    result = bank_statements.preview(db, user, body.content, operations, issues, sections)
    commit(db)
    return result


@router.post('/finance/bank-statements/{identity}/apply', response_model=BankStatementResult)
def apply_bank_statement(identity: str, body: BankStatementApply, user=Depends(require('finance.write')), db=Depends(db_session)):
    result = bank_statements.apply(db, user, identity, body.version)
    commit(db)
    return result
