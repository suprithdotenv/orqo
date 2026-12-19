from fastapi import Request
from sqlalchemy.orm import Session

from ..models import AuditLog, ExaminationEvent


def audit(db: Session, actor_id, action: str, entity_type: str, entity_id=None, detail: dict | None = None,
          request: Request | None = None) -> None:
    db.add(AuditLog(actor_id=actor_id, action=action, entity_type=entity_type,
                    entity_id=str(entity_id) if entity_id else None, detail=detail,
                    ip=request.client.host if request and request.client else None))


def exam_event(db: Session, examination_id, enrollment_id, event_type: str, payload: dict | None = None) -> None:
    db.add(ExaminationEvent(examination_id=examination_id, enrollment_id=enrollment_id,
                            event_type=event_type, payload=payload))
