"""Bounded personal stage; advance process-local continuation only after commit."""
from threading import Lock
from weakref import WeakKeyDictionary
from sqlalchemy.orm import Session
from .personal_delivery import tick

_states = WeakKeyDictionary()
_states_lock = Lock()


def personal_delivery_tick(engine):
    with _states_lock:
        state = _states.setdefault(engine, {'lock': Lock(), 'continuation': {}})
    # Concurrent calls in one process must not race its non-durable bookmark.
    # Other processes are serialized by policy row locks and source uniqueness.
    with state['lock']:
        with Session(engine) as db:
            try:
                result = tick(db, **state['continuation'])
                db.commit()
            except Exception:
                db.rollback()
                raise
        identity = result['next_policy_id']
        state['continuation'] = (
            {('resume_id' if result['resume_current_policy'] else 'after_id'): identity}
            if identity is not None else {}
        )
        return result
