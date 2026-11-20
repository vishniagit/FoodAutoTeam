"""P13c contracts reuse the exact core configuration and P7 action schemas."""
from ...services.attention_rules import AttentionSignal
from datetime import datetime
from decimal import Decimal
from typing import Literal
from pydantic import Field, StrictBool, StrictInt
from ...autopilot_schemas import Strict, Settings
from ..rule_config import Configure
from .actions import Action, Created


class DraftSettings(Settings):
    # Unlike the legacy API, a safety threshold must be explicitly supplied.
    max_step_pct: Decimal = Field(gt=0, le=25, max_digits=6, decimal_places=2)


class PolicySave(Strict):
    kind: Literal['price', 'reply', 'content']
    provider: Literal['wb', 'ozon']
    version: StrictInt = Field(ge=0)
    enabled: StrictBool
    settings: DraftSettings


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


class TrialInput(Strict):
    version: StrictInt = Field(ge=1)
    cursor: str = Field('', max_length=100)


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
    items: list[Action]
    next_cursor: str | None


class JournalEvent(Strict):
    id: str
    action: str
    actor: str
    created_at: datetime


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
    items: list[SignalTask]
    next_cursor: str | None
