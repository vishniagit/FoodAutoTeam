"""Private, role-aware projections of committee records, including print."""
from datetime import timedelta
from urllib.parse import quote

from fastapi import HTTPException

from ..committee_models import CommitteeCondition, CommitteeItem, CommitteeMeeting, CommitteeMember, CommitteeSnapshot
from ..models import Notification, now
from ..security import permissions
from . import committee_admission as admission, committee_material as material, committee_meetings as meetings
from .committee_common import get, need, policy_at, rows, staff, staff_view, timezone
from .sla import utc


def member_view(member, responded=False):
    return {'id': member.id, 'name': member.name, 'roles': member.roles, 'voting': member.voting,
            'chair': member.chair, 'substitute': member.substitute, 'responded': responded}


def entry(db, item):
    case, idea, snapshot = meetings.item_sources(db, item)
    return {
        'id': item.id, 'title': snapshot.content['title'], 'idea_id': idea.id, 'idea_version': snapshot.idea_version,
        'state': item.state, 'position': item.position, 'round_no': item.round_no, 'reason': item.reason,
        'changed': item.state in ('scheduled', 'open') and not meetings.is_current(db, case, idea, snapshot),
    }


def meeting_view(db, user, meeting, revision=None, include_agenda=True):
    roster = meetings.meeting_rows(db, meeting, CommitteeMember)
    if meeting.state == 'draft':
        from ..committee_schemas import Policy
        saved = policy_at(db, meeting.tenant_id)
        policy = saved.settings if saved else None
        people = staff(db, meeting.tenant_id)
        assignments = []
        if policy:
            for seat in Policy.model_validate(policy).members:
                substitute = seat.employee_id in meeting.replacements
                employee = people.get(seat.deputy_id if substitute else seat.employee_id)
                if employee:
                    assignments.append({'id': employee.id, 'name': employee.name, 'roles': employee.roles,
                                        'voting': seat.voting, 'chair': seat.chair, 'substitute': substitute, 'responded': False})
        agenda = [{'id': case.id, 'title': idea.title, 'idea_id': idea.id, 'idea_version': idea.version,
                   'state': 'eligible', 'position': position, 'round_no': 0, 'reason': '', 'changed': False}
                  for position, (case, idea) in enumerate(meetings.draft_queue(db, meeting), 1)]
    else:
        policy = meeting.policy_snapshot
        assignments = [member_view(member) for member in roster]
        agenda = [entry(db, item) for item in meetings.meeting_rows(db, meeting, CommitteeItem)]
    protocol = meetings.latest_protocol(db, meeting, revision) if meeting.state == 'closed' else None
    return {'id': meeting.id, 'version': meeting.version, 'state': meeting.state, 'starts_at': utc(meeting.starts_at),
        'ends_at': utc(meeting.ends_at), 'timezone': meeting.timezone, 'extraordinary': meeting.extraordinary,
        'policy_version': meeting.policy_version, 'policy': policy, 'agenda': agenda if include_agenda else [],
        'members': assignments, 'replacements': meeting.replacements if meetings.can_manage(db, user, meeting) else [], 'can_manage': meetings.can_manage(db, user, meeting),
        'can_finalize': meetings.can_finalize(user, meeting), 'protocol_revision': protocol.revision if protocol else None}


def listing(db, user):
    need(user, 'committee.read')
    tenant = user['tenant_id']
    candidates = rows(CommitteeMeeting, tenant)
    if not meetings.coordination(user):
        membership = rows(CommitteeMember, tenant).where(CommitteeMember.subject == user['id'],
            CommitteeMember.meeting_id == CommitteeMeeting.id).exists()
        condition = membership
        saved = policy_at(db, tenant)
        secretary = staff(db, tenant).get(saved.settings.get('secretary_id')) if saved else None
        if secretary and secretary.subject == user['id']:
            condition = condition | (CommitteeMeeting.state == 'draft')
        candidates = candidates.where(condition)
    recent = list(db.scalars(candidates.order_by(CommitteeMeeting.starts_at.desc(), CommitteeMeeting.id).limit(50)))
    # A scheduled slot may be more recent than an open sitting. The UI groups by state.
    return {'items': [meeting_view(db, user, row) for row in recent],
            'can_create': meetings.can_create(db, user), 'timezone': timezone(db, tenant),
            'policy_saved': policy_at(db, tenant) is not None,
            'can_review_intake': admission.can_review_intake(user)}


def ballot(row, member, show_comment, personal=False):
    return {'member': member.name, 'choice': row.choice, 'revision': row.revision,
            'comment': row.comment if show_comment else None,
            'special_opinion': row.special_opinion if personal or (show_comment and row.include_opinion) else None,
            'created_at': utc(row.created_at)}


def condition_view(db, user, condition, frozen=False):
    verifier = staff(db, condition.tenant_id).get(condition.requirement['verifier_id']) if not frozen else None
    from .committee_launch import local_today
    valid_until = (condition.evidence or {}).get('valid_until') if not frozen else None
    status = 'open' if frozen else condition.status
    if valid_until and valid_until < str(local_today(db, condition.tenant_id)):
        status = 'expired'
    return {**condition.requirement, 'id': condition.id, 'status': status, 'valid_until': valid_until,
            'version': 1 if frozen else condition.version, 'can_verify': bool(verifier and verifier.subject == user['id']
            and status != 'verified')}


def item_view(db, user, item, meeting, *, protocol=False):
    grants = permissions(user)
    financial = 'finance.read' in grants
    summary = entry(db, item)
    snapshot = get(db, CommitteeSnapshot, item.tenant_id, item.snapshot_id)
    members = {member.id: member for member in meetings.meeting_rows(db, meeting, CommitteeMember)}
    mine = next((m for m in members.values() if m.subject == user['id']), None)
    latest = meetings.latest_votes(db, item)
    voting = item.state == 'open' and not protocol
    opened = voting and not summary['changed']
    show_ballots = item.state in ('decided', 'postponed', 'withdrawn') and meeting.state != 'cancelled'
    scores, total, recommendation = meetings.score_card(db, meeting, item)
    if not financial:
        scores.pop('margin', None)
    decision = meetings.decision_for(db, item)
    result = None
    if decision:
        conditions = list(db.scalars(rows(CommitteeCondition, item.tenant_id)
                    .where(CommitteeCondition.decision_id == decision.id).order_by(CommitteeCondition.created_at, CommitteeCondition.id)))
        from ..committee_launch_models import LaunchPlan
        plan = db.scalar(rows(LaunchPlan, item.tenant_id).where(LaunchPlan.decision_id == decision.id)) if not protocol else None
        result = {'id': decision.id, 'launch_id': plan.id if plan else None, 'outcome': decision.outcome, 'reason': decision.reason if financial else None,
            'system_reason': decision.result['system_reason'], 'author': decision.author,
            'quorum': decision.result['quorum'], 'score': decision.result['score'], 'recommendation': decision.result['recommendation'],
            'conditions': [condition_view(db, user, row, protocol) for row in conditions
                           if financial or condition_visible(db, user, row)]}
    options = {identity: employee for identity, employee in staff(db, meeting.tenant_id).items()
               if identity in {member.employee_id for member in members.values()}} if opened and meetings.can_finalize(user, meeting) else {}
    shortlist = material.shortlist(db, user, snapshot, summary['idea_id'])
    suppliers = {'id': shortlist['shortlist_ref']['id'], 'revision': shortlist['revision'],
                 'entries': [{k: entry[k] for k in ('candidate_id', 'candidate_version', 'name', 'rationale')}
                             for entry in shortlist['entries']]} if shortlist else None
    return {**summary, 'version': item.version, 'meeting_id': meeting.id,
            'members': [member_view(member, identity in latest) for identity, member in members.items()],
            'employee_options': staff_view(options), 'policy': meeting.policy_snapshot,
            'material': {**material.project(snapshot, user), 'shortlist': suppliers}, 'scores': scores, 'score': total, 'recommendation': recommendation,
            'my_vote': ballot(latest[mine.id], mine, True, True) if voting and mine and mine.id in latest else None,
            'can_vote': bool(opened and mine and mine.voting and 'committee.vote' in grants),
            'can_score': bool(opened and mine),
            'can_finalize': opened and meetings.can_finalize(user, meeting),
            'can_manage': not protocol and item.state in ('scheduled', 'open') and meetings.can_manage(db, user, meeting),
            'votes': [ballot(row, members[row.member_id], financial or members[row.member_id].subject == user['id'])
                      for row in meetings.vote_history(db, item)] if show_ballots else [], 'decision': result}


def condition_visible(db, user, condition):
    people = staff(db, condition.tenant_id)
    return any(employee_id in people and people[employee_id].subject == user['id']
               for employee_id in (condition.requirement['assignee_id'], condition.requirement['verifier_id']))


def protocol_view(db, user, meeting, revision):
    meetings.access(db, user, meeting)
    protocol = meetings.latest_protocol(db, meeting, revision)
    if protocol is None:
        raise HTTPException(404, 'Выпуск протокола не найден')
    author = next((member.name for member in meetings.meeting_rows(db, meeting, CommitteeMember)
                   if member.subject == protocol.author), protocol.author)
    return {'id': protocol.id, 'revision': protocol.revision, 'author': author,
            'approved_at': utc(protocol.created_at), 'content_hash': protocol.content_hash,
            'amendment': (protocol.amendment or None) if 'finance.read' in permissions(user) else None,
            'previous_revision': protocol.revision - 1 if protocol.previous_id else None,
            'meeting': meeting_view(db, user, meeting, protocol.revision),
            'items': [item_view(db, user, get(db, CommitteeItem, meeting.tenant_id, entry['id']), meeting, protocol=True)
                      for entry in protocol.content['items']]}


def myday(db, user):
    from .access_scope_guard import context_for_actor
    context = context_for_actor(user)
    if 'committee.read' not in permissions(user) or context.blocked or context.brands.mode != 'all' or context.categories.mode != 'all':
        return []
    query = rows(Notification, user['tenant_id']).where(
        Notification.subject == user['id'], Notification.kind.in_(meetings.NOTICE_KINDS),
        Notification.resolved_at.is_(None), Notification.last_event_at >= now() - timedelta(days=14))
    return [{'id': notice.id, 'title': notice.title, 'date': utc(notice.last_event_at),
             'href': '/new-products?tab=committee&meeting=' + quote(notice.object_ref, safe='')}
            for notice in db.scalars(query.order_by(Notification.last_event_at.desc()).limit(10))]


def calendar_events(db, user, start, end):
    from datetime import datetime, time
    from zoneinfo import ZoneInfo
    from .access_scope_guard import context_for_actor
    ctx = context_for_actor(user)
    if 'committee.read' not in permissions(user) or ctx.blocked or ctx.brands.mode != 'all' or ctx.categories.mode != 'all':
        return []
    tenant = user['tenant_id']
    zone = ZoneInfo(timezone(db, tenant))
    first = datetime.combine(start, time.min, zone)
    last = datetime.combine(end + timedelta(days=1), time.min, zone)
    # Include adjacent timezone dates when meetings retain an older organization timezone.
    query = rows(CommitteeMeeting, tenant).where(CommitteeMeeting.state != 'draft',
        CommitteeMeeting.starts_at < last + timedelta(days=1), CommitteeMeeting.ends_at >= first - timedelta(days=1))
    result = []
    for meeting in db.scalars(query.order_by(CommitteeMeeting.starts_at, CommitteeMeeting.id)):
        meeting_zone = ZoneInfo(meeting.timezone)
        starts_at, ends_at = utc(meeting.starts_at), utc(meeting.ends_at)
        if not start <= starts_at.astimezone(meeting_zone).date() <= end:
            continue
        if not (meetings.can_manage(db, user, meeting) or meetings.assigned(db, user, meeting)):
            continue
        result.append({'id': meeting.id, 'title': 'Ассортиментный комитет', 'starts_at': starts_at, 'ends_at': ends_at,
            'timezone': meeting.timezone, 'status': meeting.state,
            'href': '/new-products?tab=committee&meeting=' + quote(meeting.id, safe='')})
    return result
