"""Price-free supplier selection status shared by comparison and launch."""
from typing import Literal

from .supplier_research_contracts import Strict

Assignment = Literal['primary', 'reserve']
SampleStatus = Literal['requested', 'shipped', 'received', 'evaluated', 'accepted', 'rejected']


class SelectionSummary(Strict):
    id: str
    name: str
    assignment: Assignment
    idea_id: str
    idea_rfq_id: str
    supplier_id: str
    candidate_id: str
    offer_id: str
    sample_id: str | None
    sample_status: SampleStatus | None
    sku_id: str | None
    binding_id: str | None
    version: int


class SelectionComparison(Strict):
    offer_version: int
    offer_id: str
    idea_id: str
    idea_version: int
    draft_sku_id: str | None
    sample_id: str | None
    sample_status: SampleStatus | None
    average: float | None
    conditions: list[str]
    current: list[SelectionSummary]
    can_select: bool
    can_sample: bool
