"""Strict commands for ordered, versioned task approval rounds."""
from datetime import datetime
from typing import Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, model_validator


class Input(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)


class TaskApprovalStepInput(Input):
    order: int = Field(ge=1, le=6)
    approver_user_id: str | None = Field(None, min_length=1, max_length=200)
    approver_role: str | None = Field(None, min_length=1, max_length=40)
    label: str = Field(min_length=1, max_length=150)

    @model_validator(mode='after')
    def target(self):
        if bool(self.approver_user_id) == bool(self.approver_role):
            raise ValueError('Выберите человека или роль')
        return self


class TaskApprovalTemplateInput(Input):
    name: str = Field(min_length=1, max_length=150)
    steps: list[TaskApprovalStepInput] = Field(min_length=1, max_length=6)
    active: bool = True

    @model_validator(mode='after')
    def ordered(self):
        if [s.order for s in self.steps] != list(range(1, len(self.steps)+1)):
            raise ValueError('Шаги должны идти строго по порядку от 1')
        return self


class TaskApprovalTemplatePatch(TaskApprovalTemplateInput):
    id: str = Field(min_length=1, max_length=100)
    expected_version: int = Field(ge=1, le=2147483646)


class TaskApprovalTemplateView(BaseModel):
    id: str
    name: str
    steps: list[TaskApprovalStepInput]
    active: bool
    version: int


class TaskApprovalStart(Input):
    expected_version: int = Field(ge=1, le=2147483646)
    request_key: UUID
    template_id: str | None = Field(None, min_length=1, max_length=100)
    steps: list[TaskApprovalStepInput] | None = Field(None, min_length=1, max_length=6)

    @model_validator(mode='after')
    def chain(self):
        if bool(self.template_id) == bool(self.steps):
            raise ValueError('Выберите шаблон или задайте шаги')
        if self.steps and [s.order for s in self.steps] != list(range(1, len(self.steps)+1)):
            raise ValueError('Шаги должны идти строго по порядку от 1')
        return self


class TaskApprovalDecision(Input):
    expected_version: int = Field(ge=1, le=2147483646)
    request_key: UUID
    decision: Literal['approved', 'rejected', 'skipped']
    comment: str = Field('', max_length=4000)

    @model_validator(mode='after')
    def reason(self):
        if self.decision in ('rejected', 'skipped') and not self.comment:
            raise ValueError('Для возврата или пропуска нужна причина')
        return self


class TaskApprovalStepView(BaseModel):
    id: str
    round_no: int
    step_order: int
    approver_user_id: str | None
    approver_role: str | None
    approver_name: str
    label: str
    status: Literal['waiting', 'pending', 'approved', 'rejected', 'skipped']
    requested_by: str
    decided_by: str | None
    decided_at: datetime | None
    comment: str | None
    version: int
    can_decide: bool
    can_skip: bool
