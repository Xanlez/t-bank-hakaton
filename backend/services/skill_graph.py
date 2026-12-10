from sqlalchemy import delete, insert, select
from sqlalchemy.orm import Session

from ..db.models import Achievement, Onboarding, ProfileDetails, SkillNode, SkillTestResult
from ..schemas.routes import skills


CONFIDENCE = ["low", "medium", "high"]
BASE_SKILLS = [skill for skill, node in skills.items() if node["layer"] == "base"]


def achievement_evidence(achievement: Achievement) -> tuple[int, int]:
    """Confidence and level one achievement gives to the skills it confirms."""
    if achievement.type == "olympiad" and achievement.award in {"prize", "winner"}:
        return 2, 3
    return (1 if achievement.url else 0), (1 if achievement.award == "participant" else 2)


def skill_nodes(
    onboarding: Onboarding | None, details: ProfileDetails | None,
    achievements: list[Achievement], test_results: list[SkillTestResult],
) -> list[dict]:
    """Combine evidence per skill. The most reliable source sets the level; confidence is a label, not a probability."""
    evidence: dict[str, list[tuple[int, int, str]]] = {}

    def add(skill: str, confidence: int, level: int, source: str) -> None:
        if skill in skills:
            evidence.setdefault(skill, []).append((confidence, level, source))

    if onboarding is not None:
        for skill in BASE_SKILLS:
            level = getattr(onboarding, f"skill_{skill}")
            if level is not None:
                add(skill, 0, level, "self")
        # Direction skills count only while their direction is chosen.
        for skill, level in (details.direction_skills if details else {}).items():
            if skill in skills and set(skills[skill]["directions"]) & set(onboarding.directions):
                add(skill, 0, level, "self")
    for achievement in achievements:
        confidence, level = achievement_evidence(achievement)
        for skill in achievement.skills:
            add(skill, confidence, level, "achievement")
    latest = {}
    for result in sorted(test_results, key=lambda result: result.passed_at):
        latest[result.skill] = result
    for result in latest.values():
        add(result.skill, 2, result.level, "test")

    nodes = []
    for skill in skills:
        if skill in evidence:
            confidence, level, _ = max(evidence[skill])
            nodes.append({
                "skill": skill, "level": level, "confidence": CONFIDENCE[confidence],
                "sources": sorted({source for _, _, source in evidence[skill]}),
            })
    return nodes


def rebuild_skill_nodes(db: Session, account_id: int) -> list[dict]:
    """Recompute the account's nodes after its answers, profile, achievements or test results change."""
    db.flush()
    owned = lambda model: db.scalars(select(model).where(model.account_id == account_id)).all()
    nodes = skill_nodes(
        db.get(Onboarding, account_id, populate_existing=True), db.get(ProfileDetails, account_id, populate_existing=True),
        owned(Achievement), owned(SkillTestResult),
    )
    db.execute(delete(SkillNode).where(SkillNode.account_id == account_id))
    if nodes:
        db.execute(insert(SkillNode), [{"account_id": account_id, **node} for node in nodes])
    return nodes
