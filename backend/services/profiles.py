from datetime import datetime, timezone

from sqlalchemy import case, func
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from ..config import CONSENT_VERSION
from ..db.models import Profile
from ..schemas.routes import QuizProfile


def store_profile(db: Session, account_id: int, profile: QuizProfile) -> Profile:
    statement = insert(Profile).values(
        account_id=account_id,
        answers=profile.answers.model_dump(mode="json"),
        route_plan=profile.plan.model_dump(mode="json"),
        consent_version=CONSENT_VERSION,
        consent_recorded_at=datetime.now(timezone.utc),
    )
    excluded = statement.excluded
    statement = statement.on_conflict_do_update(
        index_elements=[Profile.account_id],
        set_={
            "answers": excluded.answers,
            "route_plan": excluded.route_plan,
            "consent_version": excluded.consent_version,
            "consent_recorded_at": case(
                (
                    (Profile.answers == excluded.answers) & (Profile.consent_version == excluded.consent_version),
                    Profile.consent_recorded_at,
                ),
                else_=excluded.consent_recorded_at,
            ),
            "updated_at": func.now(),
        },
    ).returning(Profile)
    saved = db.scalars(statement, execution_options={"populate_existing": True}).one()
    db.commit()
    return saved
