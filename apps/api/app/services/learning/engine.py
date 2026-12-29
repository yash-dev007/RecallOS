"""Brain Test question generation + answer evaluation (spec §8.3–8.5).

Both live (Sarvam 105B structured) and mock paths funnel through the same
Pydantic schemas, so persisted records never depend on which mode produced them.
"""

from __future__ import annotations

import json
import re
from typing import Literal

from pydantic import BaseModel, Field

from app.services.sarvam.client import get_sarvam_client, key_terms

RUBRIC = {
    "conceptual_correctness": 0.40,
    "coverage": 0.30,
    "reasoning": 0.20,
    "application": 0.10,
}


class GeneratedQuestion(BaseModel):
    evidence: str = ""
    # 1-based index into the numbered evidence_candidates sent with the request;
    # lets the model cite a verbatim sentence without copying it (which it often
    # paraphrases in non-Latin scripts).
    evidence_index: int | None = None
    prompt: str
    question_type: str = "explanation"
    expected_concepts: list[str] = Field(default_factory=list)
    difficulty: str = "medium"
    source_references: list[int] = Field(default_factory=list)


class GeneratedQuestions(BaseModel):
    questions: list[GeneratedQuestion] = Field(default_factory=list)


class ConceptAssessment(BaseModel):
    concept: str
    understood: bool = False
    note: str = ""


class EvaluationResult(BaseModel):
    score: float = Field(ge=0, le=100, allow_inf_nan=False)
    confidence: Literal["low", "medium", "high"]
    understood_concepts: list[str] = Field(default_factory=list)
    missing_concepts: list[str] = Field(default_factory=list)
    misconceptions: list[str] = Field(default_factory=list)
    concept_assessments: list[ConceptAssessment] = Field(default_factory=list)
    feedback: str = ""
    source_references: list[int] = Field(default_factory=list)
    next_action: Literal["ask_follow_up", "next_concept", "explain_and_revise", "clarify"]


class FollowUp(BaseModel):
    prompt: str
    focus_concept: str = ""


class ExtractedConcept(BaseModel):
    name: str
    summary: str = ""
    evidence: str = ""


class ExtractedConcepts(BaseModel):
    concepts: list[ExtractedConcept] = Field(default_factory=list)


# --------------------------------------------------------------------- mock AI


def passages(text: str) -> list[str]:
    """Keep intact sentences for recall, skipping running headers and download ads."""
    text = re.sub(r"(?<=\w)[\u00ad-]\s+(?=[a-z])", "", text)
    text = re.sub(r"\s+", " ", text).replace("\u00ad", "")
    text = re.sub(r"^.{0,55}?\s+\d+\s+Chapter\s+\d+\s+", "", text)
    text = re.sub(r"^([B-HJ-Z]) ([a-z]+)\b", r"\1\2", text)
    lines = re.split(r"(?<=[.!?।])[’”]?\s+", text)
    return [
        line.strip(" …‘“’”")
        for line in lines
        if 8 <= len(line.split()) <= 32
        and len(line) <= 220
        and not re.search(r"ebook|subscribe|newsletter|https?://|\d{2,} Free", line, re.IGNORECASE)
        and not re.search(r"[\ue000-\uf8ff]|^[^.!?]{1,35} \d+ [a-zA-Z]", line)
        and not re.search(r"\b(?:Dr|Mrs?|Ms|St|Prof)\.$", line)
        and not line[0].islower()
        and not line[0].isdigit()
        and line.endswith((".", "?", "!", "।"))
    ]


def recall_prompt(sentence: str) -> tuple[str, str]:
    """Leave both sides of the missing phrase visible as retrieval cues."""
    words = sentence.split()
    if len(words) < 8:
        return "What is the main idea of this passage?", sentence
    # Prefer a name, place, or distinctive content word over a run of filler words.
    matches = list(re.finditer(r"[^\W\d_]+(?:[-’'][^\W\d_]+)*", sentence))
    choices = [
        m
        for m in matches[1:]
        if len(m.group()) >= 4
        and m.group().lower()
        not in {"alongside", "before", "after", "through", "because", "without", "would", "should"}
    ]
    if choices:
        term = max(choices, key=lambda m: (m.group().istitle(), len(m.group())))
        return sentence[: term.start()] + "____" + sentence[term.end() :], term.group()
    start = len(words) // 3
    end = start + max(2, len(words) // 4)
    cue = " ".join([*words[:start], "____", *words[end:]])
    return cue, " ".join(words[start:end])


def mock_questions(payload_text: str, count: int = 5) -> list[dict]:
    try:
        text = str(json.loads(payload_text).get("passages", payload_text))
    except json.JSONDecodeError:
        text = payload_text
    parts = re.split(r"\[page (\d+)\]", text)
    pages = list(zip(parts[1::2], parts[2::2])) or [(None, text)]
    candidates = [(page, line) for page, block in pages for line in passages(block)]
    if not candidates:
        page, block = max(pages, key=lambda pair: len(pair[1]))
        candidates = [(page, block.strip()[:220])]
    out = []
    for page, line in candidates[:count]:
        prompt, answer = recall_prompt(line)
        out.append(
            {
                "prompt": prompt,
                "evidence": line,
                "question_type": "explanation",
                "expected_concepts": [answer],
                "difficulty": "easy",
                "source_references": [int(page)] if page else [],
            }
        )
    return out


def mock_evaluation(payload_text: str) -> dict:
    """Deterministic rubric evaluation (mock mode). Keyword coverage based."""
    try:
        payload = json.loads(payload_text)
    except json.JSONDecodeError:
        payload = {}
    answer = str(payload.get("answer", ""))
    expected: list[str] = [str(c) for c in payload.get("expected_concepts", [])]
    answer_terms = set(key_terms(answer, 200)) | set(re.findall(r"[a-z']+", answer.lower()))

    exact = (
        "____" in payload.get("question", "")
        and len(expected) == 1
        and expected[0].casefold() == answer.strip(" .!?").casefold()
    )
    understood, missing, assessments = [], [], []
    for concept in expected:
        tokens = [t for t in re.findall(r"[a-z']+", concept.lower()) if len(t) > 2]
        hit = exact or (
            bool(tokens) and sum(t in answer_terms for t in tokens) >= max(1, len(tokens) // 2)
        )
        if hit:
            understood.append(concept)
        else:
            missing.append(concept)
        assessments.append(
            ConceptAssessment(
                concept=concept, understood=hit, note="covered" if hit else "not addressed"
            )
        )

    coverage = len(understood) / len(expected) if expected else 0.0
    words = len(answer.split())
    reasoning = min(1.0, words / 60.0)
    correctness = coverage
    requires_app = bool(payload.get("requires_application"))
    if requires_app:
        score = 100 * (0.4 * correctness + 0.3 * coverage + 0.2 * reasoning + 0.1 * coverage)
    else:
        score = 100 * (0.4 * correctness + 0.3 * coverage + 0.3 * reasoning)
        score = score / 0.9 * 0.9  # weights already renormalised above

    if exact:
        score = 100.0
        confidence = "high"
    elif words < 8 or not expected:
        confidence = "low"
    elif words >= 25 and coverage >= 0.7:
        confidence = "high"
    else:
        confidence = "medium"

    if confidence == "low":
        next_action = "clarify"
        feedback = "Your answer was too short or unclear to judge reliably. Add a sentence or two and try again."
    elif score >= 75:
        next_action = "next_concept"
        feedback = "Strong answer — you covered the key ideas. Moving on."
    elif score >= 40:
        next_action = "ask_follow_up"
        feedback = "Partial understanding. Missing: " + (", ".join(missing) or "some detail") + "."
    else:
        next_action = "explain_and_revise"
        feedback = (
            "This needs another look. Re-read the passage, then we will revisit: "
            + (", ".join(missing) or "the main idea")
            + "."
        )

    return {
        "score": round(score, 1),
        "confidence": confidence,
        "understood_concepts": understood,
        "missing_concepts": missing,
        "misconceptions": [],
        "concept_assessments": [a.model_dump() for a in assessments],
        "feedback": feedback,
        "source_references": payload.get("source_references", []),
        "next_action": next_action,
    }


# ------------------------------------------------------------------ live paths


def generate_questions(
    context_text: str, count: int = 5, candidates: list[str] | None = None
) -> GeneratedQuestions:
    client = get_sarvam_client()
    data: dict = {"passages": context_text, "count": count}
    if candidates:
        data["evidence_candidates"] = [
            {"n": i + 1, "text": sentence} for i, sentence in enumerate(candidates)
        ]
    payload = json.dumps(data)
    from app.prompts import QUESTION_GENERATOR_SYSTEM

    result = client.generate_structured(
        [{"role": "user", "content": payload}], GeneratedQuestions, QUESTION_GENERATOR_SYSTEM
    )
    return result


def evaluate_answer(
    question_prompt: str,
    expected_concepts: list[str],
    answer: str,
    requires_application: bool,
    source_pages: list[int],
    evidence: str = "",
) -> EvaluationResult:
    client = get_sarvam_client()
    payload = json.dumps(
        {
            "question": question_prompt,
            "source_excerpt": evidence,
            "expected_concepts": expected_concepts,
            "answer": answer,
            "requires_application": requires_application,
            "source_references": source_pages,
        }
    )
    from app.prompts import EVALUATOR_SYSTEM

    result = client.generate_structured(
        [{"role": "user", "content": payload}], EvaluationResult, EVALUATOR_SYSTEM
    )
    if source_pages:
        allowed = set(source_pages)
        result.source_references = [
            p for p in result.source_references if p in allowed
        ] or source_pages[:1]
    return result


def generate_follow_up(question_prompt: str, missing: list[str], answer: str) -> FollowUp:
    client = get_sarvam_client()
    payload = json.dumps(
        {"question": question_prompt, "missing_concepts": missing, "answer": answer}
    )
    from app.prompts import FOLLOW_UP_SYSTEM

    return client.generate_structured(
        [{"role": "user", "content": payload}], FollowUp, FOLLOW_UP_SYSTEM
    )
