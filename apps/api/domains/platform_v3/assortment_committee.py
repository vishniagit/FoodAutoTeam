from fastapi import APIRouter, Depends, Query

from ... import committee_schemas as s
from ...committee_models import CommitteeMeeting
from ...security import actor, db_session, require
from ...services import committee_admission as admission, committee_meetings as meetings, committee_views as views
from ...services.committee_common import command, get, save_settings, settings
from .ops_common import private_response, whole_assortment

router = APIRouter(tags=['platform-assortment-committee'],
                   dependencies=[Depends(private_response), Depends(whole_assortment)])
BASE = '/assortment-committee'
IDEA = '/new-products/ideas/{identity}/committee'
MEETING = BASE + '/meetings/{identity}'
ITEM = BASE + '/items/{identity}'


@router.get('/settings/assortment-committee', response_model=s.SettingsView)
def policy(user=Depends(actor), db=Depends(db_session)):
    return settings(db, user)


@router.put('/settings/assortment-committee', response_model=s.SettingsView)
def update_policy(body: s.SettingsCommand, user=Depends(actor), db=Depends(db_session)):
    def apply():
        identity = save_settings(db, user, body)
        meetings.ensure_weekly_draft(db, user)
        return identity
    command(db, user, 'settings', '', body, apply)
    return settings(db, user)


@router.get(IDEA, response_model=s.CaseView)
def idea_case(identity: str, user=Depends(require('committee.read')), db=Depends(db_session)):
    return admission.visible_case(db, user, identity)


@router.put(IDEA + '/concept', response_model=s.CaseView)
def idea_concept(identity: str, body: s.ConceptEdit, user=Depends(require('ideas.write')), db=Depends(db_session)):
    command(db, user, 'concept', identity, body, lambda: admission.edit_concept(db, user, identity, body))
    return idea_case(identity, user, db)


@router.post(IDEA + '/triage', response_model=s.CaseView)
def triage(identity: str, body: s.Triage, user=Depends(require('ideas.write')), db=Depends(db_session)):
    command(db, user, 'triage', identity, body, lambda: admission.triage(db, user, identity, body))
    return idea_case(identity, user, db)


@router.put(IDEA + '/market-review', response_model=s.CaseView)
def market_review(identity: str, body: s.MarketReview, user=Depends(require('committee.market_review')), db=Depends(db_session)):
    command(db, user, 'market-review', identity, body, lambda: admission.review(db, user, identity, body, 'market'))
    return idea_case(identity, user, db)


@router.put(IDEA + '/finance-review', response_model=s.CaseView)
def finance_review(identity: str, body: s.FinanceReview, user=Depends(require('committee.finance_review')), db=Depends(db_session)):
    command(db, user, 'finance-review', identity, body, lambda: admission.review(db, user, identity, body, 'finance'))
    return idea_case(identity, user, db)


@router.post(IDEA + '/filter', response_model=s.CaseView)
def filter_idea(identity: str, body: s.AdmissionFilter, user=Depends(require('committee.filter')), db=Depends(db_session)):
    command(db, user, 'filter', identity, body, lambda: admission.filter_case(db, user, identity, body))
    return idea_case(identity, user, db)


@router.get(BASE + '/intake', response_model=s.QueueView)
def intake(user=Depends(require('committee.read')), db=Depends(db_session)):
    return {'items': admission.intake(db, user)}


@router.get(BASE + '/eligible', response_model=s.QueueView)
def eligible(user=Depends(require('committee.read')), db=Depends(db_session)):
    if not meetings.coordination(user):
        return {'items': []}
    return {'items': [admission.case_view(db, user, idea, case) for case, idea in admission.current_queue(db, user['tenant_id'])]}


@router.get(BASE + '/meetings', response_model=s.MeetingsView)
def meeting_list(user=Depends(require('committee.read')), db=Depends(db_session)):
    return views.listing(db, user)


@router.post(BASE + '/meetings', response_model=s.MeetingView, status_code=201)
def create_meeting(body: s.MeetingCreate, user=Depends(require('committee.finalize')), db=Depends(db_session)):
    identity = command(db, user, 'meeting-create', '', body, lambda: meetings.create(db, user, body))
    return meeting_detail(identity, user, db)


@router.get(MEETING, response_model=s.MeetingView)
def meeting_detail(identity: str, user=Depends(require('committee.read')), db=Depends(db_session)):
    meeting = get(db, CommitteeMeeting, user['tenant_id'], identity)
    meetings.access(db, user, meeting)
    return views.meeting_view(db, user, meeting)


@router.post(MEETING + '/actions', response_model=s.MeetingView)
def meeting_action(identity: str, body: s.MeetingAction, user=Depends(require('committee.read')), db=Depends(db_session)):
    command(db, user, 'meeting-action', identity, body, lambda: meetings.meeting_action(db, user, identity, body))
    return meeting_detail(identity, user, db)


@router.post(MEETING + '/agenda', response_model=s.MeetingView)
def meeting_agenda(identity: str, body: s.AgendaCommand, user=Depends(require('committee.read')), db=Depends(db_session)):
    command(db, user, 'meeting-agenda', identity, body, lambda: meetings.edit_agenda(db, user, identity, body))
    return meeting_detail(identity, user, db)


@router.get(MEETING + '/protocol', response_model=s.ProtocolView)
def protocol(identity: str, revision: int | None = Query(None, ge=1),
             user=Depends(require('committee.read')), db=Depends(db_session)):
    return views.protocol_view(db, user, get(db, CommitteeMeeting, user['tenant_id'], identity), revision)


@router.get(ITEM, response_model=s.ItemView)
def item_detail(identity: str, user=Depends(require('committee.read')), db=Depends(db_session)):
    item, meeting = meetings.item_access(db, user, identity)
    return views.item_view(db, user, item, meeting)


@router.post(ITEM + '/actions', response_model=s.ItemView)
def item_action(identity: str, body: s.ItemAction, user=Depends(require('committee.read')), db=Depends(db_session)):
    command(db, user, 'item-action', identity, body, lambda: meetings.item_action(db, user, identity, body))
    return item_detail(identity, user, db)


@router.put(ITEM + '/scores', response_model=s.ItemView)
def scores(identity: str, body: s.Scores, user=Depends(require('committee.read')), db=Depends(db_session)):
    command(db, user, 'scores', identity, body, lambda: meetings.score(db, user, identity, body))
    return item_detail(identity, user, db)


@router.put(ITEM + '/vote', response_model=s.ItemView)
def vote(identity: str, body: s.Vote, user=Depends(require('committee.vote')), db=Depends(db_session)):
    command(db, user, 'vote', identity, body, lambda: meetings.vote(db, user, identity, body))
    return item_detail(identity, user, db)


@router.post(ITEM + '/finalize', response_model=s.ItemView)
def finalize(identity: str, body: s.CommitteeFinalize, user=Depends(require('committee.finalize')), db=Depends(db_session)):
    command(db, user, 'finalize', identity, body, lambda: meetings.finalize(db, user, identity, body))
    return item_detail(identity, user, db)


@router.post(BASE + '/conditions/{identity}/verify', response_model=s.ItemView)
def verify(identity: str, body: s.ConditionVerification, user=Depends(require('committee.read')), db=Depends(db_session)):
    target = command(db, user, 'condition-verify', identity, body, lambda: meetings.verify_condition(db, user, identity, body))
    return item_detail(target, user, db)
