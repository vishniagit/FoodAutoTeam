"""P16 contracts; legacy writers remain authoritative for access and versions."""
from datetime import datetime
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator
from ..workspace_v2 import RuleConfig, ScheduleInput, ScheduleEdit
from ..business_calendar import CalendarSettings, Preview
from ..approvals import DecisionInput, NewApproval
from ..task_types import Create
from ..approval_policies import PolicyInput


class DecisionPolicy(PolicyInput):
    object_type: str
    allowed_roles: list[str] = Field(default_factory=list)


class DecisionPolicies(BaseModel):
    items: list[DecisionPolicy]
    can_configure: bool


class TaskToolsInput(BaseModel):
    model_config = ConfigDict(extra='forbid')


class SignalTaskRuleWrite(RuleConfig):
    model_config = ConfigDict(extra='forbid')


class TaskRulePerson(BaseModel):
    value: str
    label: str
    roles: list[str]


class SignalTaskRule(BaseModel):
    code: str
    name: str
    role: str
    role_name: str
    mode: Literal['disabled', 'observe', 'active']
    version: int
    config: dict[str, int]
    assignee_id: str | None
    days: int
    created: int
    last_run_at: str | None
    open: int
    overdue: int
    unassigned: int
    high: int
    closed: int
    mass: int
    held: int
    hints: list[str]


class SignalTaskRules(BaseModel):
    items: list[SignalTaskRule]
    people: list[TaskRulePerson]
    can_configure: bool


class SignalTaskRuleTrial(BaseModel):
    items: list['SignalTaskTrialItem']
    signals: int
    held: int
    mode: str
    external_requests: int = 0
    changes: list['SignalTaskTrialChange']
    result: dict
    projected: bool


class SignalTaskTrialChange(BaseModel):
    action: Literal['create', 'close', 'merge', 'assign', 'raise', 'update']
    title: str
    task_id: str | None
    before: dict | None
    after: dict


class SignalTaskTrialItem(BaseModel):
    ref: str
    title: str
    priority: str
    role: str
    assignee_id: str | None
    due_at: datetime


class SignalTaskRuleChange(BaseModel):
    id: str
    at: datetime
    actor: str
    detail: dict


class SignalTaskRuleHistory(BaseModel):
    items: list[SignalTaskRuleChange]


class TaskTemplateWrite(TaskToolsInput):
    version: int = Field(ge=0)
    title: str = Field(min_length=3, max_length=200)
    steps: list[str] = Field(min_length=1, max_length=20)
    business_minutes: int = Field(ge=1, le=100000)

    @field_validator('title')
    @classmethod
    def title_clean(cls, value):
        if len(value.strip()) < 3: raise ValueError('Введите название задачи')
        return value.strip()

    @field_validator('steps')
    @classmethod
    def steps_clean(cls, value):
        if any(not step.strip() or len(step.strip()) > 200 for step in value):
            raise ValueError('Пункты чек-листа: 1–200 символов')
        return [step.strip() for step in value]


class TaskToolsTemplate(BaseModel):
    code: str
    title: str
    role: str
    role_name: str
    steps: list[str]
    business_minutes: int
    minutes_per_day: int = 540
    version: int
    can_create: bool


class TaskToolsTemplates(BaseModel):
    items: list[TaskToolsTemplate]
    can_edit: bool


class TaskTemplateCreate(Create):
    version: int = Field(ge=0)


class TaskApprovalItem(BaseModel):
    id: str
    title: str
    description: str
    requester: str
    version: int
    status: str
    effective_status: str
    can_decide: bool
    pending_roles: list[str]
    created_at: datetime
    decisions: list[dict]


class TaskApprovalList(BaseModel):
    items: list[TaskApprovalItem]
    can_create: bool
    routes: list['TaskApprovalRoute']


class TaskApprovalRoute(BaseModel):
    id: str
    name: str
    roles: list[str]
    mode: str
    version: int


class RecurringTaskSchedule(BaseModel):
    weekdays: list[int] = Field(default_factory=list)
    interval_days: int = 1
    anchor_on: str | None = None
    assignee_id: str | None = None
    id: str
    title: str
    role: str
    role_name: str
    priority: Literal['normal','high']
    every: Literal['day','week','month','workday','interval']
    weekday: int | None
    monthday: int | None
    move_to_workday: bool
    due_days: int
    active: bool
    next_on: str | None
    described: str
    version: int
    steps: list[str]
    product: dict | None
    open_task: dict | None


class RecurringTaskSchedules(BaseModel):
    items: list[RecurringTaskSchedule]
    can_write: bool
    roles: dict[str, str]


class WorkingCalendarResult(CalendarSettings):
    can_edit: bool


class WorkingDeadlineResult(BaseModel):
    due_at: datetime
    work_minutes: int
    elapsed_minutes: float
    skipped_dates: list[str]
    calendar_version: int
    timezone: str


class TaskToolsIdentity(BaseModel):
    id: str
