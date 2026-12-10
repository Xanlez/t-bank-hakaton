from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from ..db.models import Account, Achievement, Onboarding, ProfileDetails, SkillNode, SkillTestResult
from ..schemas.profile import ProfileUpdate
from ..schemas.routes import skills
from .onboarding import exam_list, replace_exams, saved_answers
from .skill_graph import rebuild_skill_nodes


DETAIL_FIELDS = [
    "display_name", "school_profile", "target_institutions", "programming_languages",
    "link_github", "link_codeforces", "link_stepik", "link_portfolio", "direction_skills",
]
BASE_SKILL_FIELDS = ["skill_math", "skill_algorithms", "skill_programming", "skill_english"]
SKILL_ORDER = {skill: position for position, skill in enumerate(skills)}
ACHIEVEMENT_FIELDS = ["type", "title", "year", "result", "url", "level", "award", "skills"]


def rows(db: Session, model, account_id: int, order):
    return db.scalars(select(model).where(model.account_id == account_id).order_by(order)).all()


def profile_response(db: Session, account: Account):
    details = db.get(ProfileDetails, account.id, populate_existing=True)
    onboarding = db.get(Onboarding, account.id, populate_existing=True)
    # A node can outlive its skill in shared/questions.json until the graph is rebuilt.
    nodes = [node for node in rows(db, SkillNode, account.id, SkillNode.skill) if node.skill in SKILL_ORDER]
    empty = ProfileUpdate().model_dump(include=set(DETAIL_FIELDS))
    return {"profile": {
        "email": account.email,
        "answers": saved_answers(db, account.id),
        "details": {name: getattr(details, name) for name in DETAIL_FIELDS} if details else empty,
        "base_skills": {name: getattr(onboarding, name, None) for name in BASE_SKILL_FIELDS},
        "exams": exam_list(db, account.id),
        "achievements": [
            {name: getattr(achievement, name) for name in ACHIEVEMENT_FIELDS}
            for achievement in rows(db, Achievement, account.id, Achievement.id)
        ],
        "skill_nodes": [
            {"skill": node.skill, "level": node.level, "confidence": node.confidence, "sources": node.sources}
            for node in sorted(nodes, key=lambda node: SKILL_ORDER[node.skill])
        ],
        "test_results": [
            {"skill": result.skill, "level": result.level, "score": result.score, "passed_at": result.passed_at}
            for result in rows(db, SkillTestResult, account.id, SkillTestResult.passed_at)
        ],
    }}


def store_profile(db: Session, account_id: int, profile: ProfileUpdate) -> None:
    """Replace the editable part of the profile and recompute the skill graph."""
    values = profile.model_dump(mode="json")
    details = {name: values[name] for name in DETAIL_FIELDS}
    statement = insert(ProfileDetails).values(account_id=account_id, **details)
    db.execute(statement.on_conflict_do_update(
        index_elements=[ProfileDetails.account_id], set_={**details, "updated_at": func.now()},
    ))

    db.execute(delete(Achievement).where(Achievement.account_id == account_id))
    if values["achievements"]:
        db.execute(insert(Achievement), [{"account_id": account_id, **item} for item in values["achievements"]])

    replace_exams(db, account_id, values["exams"])
    # Base skills live next to the questionnaire answers, so they are saved once the questionnaire is passed.
    db.execute(update(Onboarding).where(Onboarding.account_id == account_id).values(
        **{name: values[name] for name in BASE_SKILL_FIELDS}, exams_passed=bool(values["exams"]), updated_at=func.now(),
    ))
    rebuild_skill_nodes(db, account_id)
    db.commit()
