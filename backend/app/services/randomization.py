"""Deterministic, reproducible per-student paper generation.

Fairness model (explicit, not statistical): within each pool, selection is stratified by difficulty
quota and marks must be uniform inside each stratum (validated), so every student gets the same
question count, topic/pool coverage, difficulty mix and total marks. Parameterised variants share the
same evaluation spec; we make NO claim of measured difficulty equivalence between variants.
"""
import hashlib
import random
import secrets
from dataclasses import dataclass

from ..models import Examination, QType, Question


@dataclass
class PaperItem:
    question: Question
    variant_id: object | None
    option_order: list | None


def new_seed() -> bytes:
    return secrets.token_bytes(16)


def _rng(seed: bytes) -> random.Random:
    return random.Random(int.from_bytes(hashlib.sha256(seed).digest()[:16], "big"))


def validate_exam_config(exam: Examination, questions: dict) -> list[str]:
    """questions: id -> Question (all pool members). Returns human-readable problems."""
    errs: list[str] = []
    if not exam.pools:
        return ["Exam has no question pools"]
    for pool in exam.pools:
        mem = [questions[m.question_id] for m in pool.members if m.question_id in questions]
        label = f"Pool '{pool.name}'"
        if pool.pick_count < 1:
            errs.append(f"{label}: pick_count must be >= 1")
            continue
        if len(mem) < pool.pick_count:
            errs.append(f"{label}: needs at least {pool.pick_count} questions, has {len(mem)}")
            continue
        for q in mem:
            if q.status.value != "approved":
                errs.append(f"{label}: question '{q.title}' is not approved")
            if q.qtype == QType.coding:
                errs.extend(_coding_problems(q, label))
            if q.qtype in (QType.mcq, QType.multi_select):
                correct = sum(1 for o in q.options if o.is_correct)
                if len(q.options) < 2 or correct < 1 or (q.qtype == QType.mcq and correct != 1):
                    errs.append(f"{label}: question '{q.title}' has invalid options/answer key")
        if pool.quota:
            if sum(pool.quota.values()) != pool.pick_count:
                errs.append(f"{label}: difficulty quota must sum to pick_count")
            for d, c in pool.quota.items():
                strata = [q for q in mem if q.difficulty == d]
                if len(strata) < c:
                    errs.append(f"{label}: needs {c} '{d}' questions, has {len(strata)}")
                if len({q.marks for q in strata}) > 1:
                    errs.append(f"{label}: '{d}' questions have unequal marks; totals would differ between students")
        else:
            if len({q.marks for q in mem}) > 1:
                errs.append(f"{label}: questions have unequal marks; totals would differ between students")
    return errs


def _coding_problems(q: Question, label: str) -> list[str]:
    errs = []
    from sqlalchemy.orm import object_session
    db = object_session(q)
    if db is None:
        return errs
    from ..models import TestCase
    cases = db.query(TestCase).filter(TestCase.question_id == q.id).all()
    if not cases:
        errs.append(f"{label}: coding question '{q.title}' has no test cases")
    if q.variants:
        for v in q.variants:
            if not any(c.variant_id == v.id or c.variant_id is None for c in cases):
                errs.append(f"{label}: variant '{v.label}' of '{q.title}' has no test cases")
    return errs


def generate_paper(exam: Examination, questions: dict, seed: bytes) -> list[PaperItem]:
    rng = _rng(seed)
    chosen: list[Question] = []
    for pool in exam.pools:
        mem = sorted((questions[m.question_id] for m in pool.members), key=lambda q: str(q.id))
        if pool.quota:
            for d in sorted(pool.quota):
                cands = [q for q in mem if q.difficulty == d]
                chosen.extend(rng.sample(cands, pool.quota[d]))
        else:
            chosen.extend(rng.sample(mem, pool.pick_count))
    if exam.shuffle_questions:
        rng.shuffle(chosen)
    items = []
    for q in chosen:
        vid = None
        if q.variants:
            vid = rng.choice(sorted(q.variants, key=lambda v: str(v.id))).id
        order = None
        if q.qtype in (QType.mcq, QType.multi_select):
            ids = [o.id for o in q.options]
            if exam.shuffle_options:
                rng.shuffle(ids)
            order = [str(i) for i in ids]
        items.append(PaperItem(q, vid, order))
    return items
