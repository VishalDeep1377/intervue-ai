"""Lightweight, deterministic QuestionClassifier with prompt-injection sanitization."""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Literal

QuestionCategory = Literal[
    "DSA",
    "Programming",
    "System Design",
    "Database",
    "Operating Systems",
    "Computer Networks",
    "Machine Learning",
    "Generative AI and LLMs",
    "Behavioural",
    "HR",
    "Project-related",
    "General Technical",
]

# Ordered rules: (category, default_topic, weighted_keywords)
_CATEGORY_RULES: tuple[tuple[QuestionCategory, str, tuple[tuple[str, float], ...]], ...] = (
    (
        "DSA",
        "Data Structures & Algorithms",
        (
            ("binary search", 3.0),
            ("linked list", 3.0),
            ("hash map", 3.0),
            ("hashmap", 3.0),
            ("dynamic programming", 3.5),
            ("time complexity", 3.0),
            ("space complexity", 3.0),
            ("big-o", 3.0),
            ("big o", 3.0),
            ("tree", 2.0),
            ("graph", 2.2),
            ("bfs", 3.0),
            ("dfs", 3.0),
            ("trie", 3.0),
            ("heap", 2.5),
            ("stack", 1.8),
            ("queue", 1.8),
            ("sliding window", 3.0),
            ("two pointers", 3.0),
            ("recursion", 2.0),
            ("sorting", 2.0),
            ("array", 1.5),
        ),
    ),
    (
        "Generative AI and LLMs",
        "LLMs & RAG",
        (
            ("llm", 3.5),
            ("large language model", 3.5),
            ("generative ai", 3.5),
            ("rag", 3.2),
            ("retrieval augmented", 3.2),
            ("transformer", 3.0),
            ("attention mechanism", 3.0),
            ("fine-tuning", 2.8),
            ("fine tuning", 2.8),
            ("prompt injection", 3.0),
            ("prompt engineering", 2.8),
            ("hallucination", 2.8),
            ("embedding", 2.2),
            ("vector database", 2.8),
            ("tokenization", 2.5),
        ),
    ),
    (
        "Machine Learning",
        "ML Fundamentals",
        (
            ("machine learning", 3.2),
            ("overfitting", 3.0),
            ("underfitting", 3.0),
            ("bias-variance", 3.2),
            ("bias variance", 3.2),
            ("gradient descent", 3.0),
            ("random forest", 3.0),
            ("xgboost", 3.0),
            ("neural network", 2.8),
            ("cross-validation", 2.8),
            ("precision", 2.0),
            ("recall", 2.0),
            ("f1 score", 2.8),
            ("supervised", 2.2),
            ("unsupervised", 2.2),
            ("regression", 2.2),
            ("classification", 1.8),
        ),
    ),
    (
        "System Design",
        "Distributed Architecture",
        (
            ("system design", 3.5),
            ("url shortener", 3.5),
            ("rate limiter", 3.5),
            ("load balancer", 3.0),
            ("microservices", 2.8),
            ("sharding", 3.0),
            ("partitioning", 2.5),
            ("consistent hashing", 3.2),
            ("cap theorem", 3.2),
            ("scalability", 2.6),
            ("high availability", 2.8),
            ("message queue", 2.6),
            ("kafka", 2.5),
            ("cdn", 2.4),
            ("caching", 2.2),
            ("distributed", 2.2),
        ),
    ),
    (
        "Database",
        "Databases & SQL",
        (
            ("database", 2.5),
            ("sql", 2.8),
            ("nosql", 2.8),
            ("postgresql", 2.8),
            ("mysql", 2.8),
            ("mongodb", 2.8),
            ("acid", 3.2),
            ("normalization", 3.0),
            ("indexing", 2.6),
            ("b-tree", 3.0),
            ("transaction", 2.2),
            ("isolation level", 3.0),
            ("deadlock", 2.0),
            ("primary key", 2.5),
            ("foreign key", 2.5),
            ("join", 1.8),
        ),
    ),
    (
        "Operating Systems",
        "OS & Concurrency",
        (
            ("operating system", 3.2),
            ("process", 2.0),
            ("thread", 2.2),
            ("mutex", 3.0),
            ("semaphore", 3.0),
            ("deadlock", 2.8),
            ("virtual memory", 3.2),
            ("paging", 3.0),
            ("context switch", 3.0),
            ("scheduling", 2.4),
            ("race condition", 2.8),
            ("kernel", 2.6),
            ("concurrency", 2.2),
        ),
    ),
    (
        "Computer Networks",
        "Networking & Protocols",
        (
            ("tcp", 3.0),
            ("udp", 3.0),
            ("http", 2.5),
            ("https", 2.5),
            ("dns", 3.0),
            ("tls", 3.0),
            ("ssl", 2.8),
            ("osi model", 3.2),
            ("websocket", 2.6),
            ("ip address", 2.6),
            ("latency", 1.6),
            ("firewall", 2.4),
            ("cors", 2.4),
        ),
    ),
    (
        "Programming",
        "Language & Software Concepts",
        (
            ("python", 2.2),
            ("javascript", 2.2),
            ("typescript", 2.2),
            ("java", 2.0),
            ("c++", 2.2),
            ("object-oriented", 2.8),
            ("polymorphism", 3.0),
            ("inheritance", 2.6),
            ("encapsulation", 2.8),
            ("closure", 2.8),
            ("async", 2.2),
            ("garbage collection", 2.8),
            ("solid principles", 3.0),
            ("design pattern", 2.6),
            ("unit test", 2.2),
        ),
    ),
    (
        "Project-related",
        "Candidate Project Deep Dive",
        (
            ("your project", 3.5),
            ("recent project", 3.5),
            ("architecture of your", 3.2),
            ("you built", 3.0),
            ("you implemented", 2.8),
            ("tech stack", 2.6),
            ("walk me through your", 2.8),
            ("favorite project", 3.2),
            ("capstone", 3.0),
        ),
    ),
    (
        "Behavioural",
        "STAR Behavioral",
        (
            ("tell me about a time", 3.8),
            ("describe a situation", 3.5),
            ("disagreement", 3.2),
            ("conflict", 3.0),
            ("challenging", 2.2),
            ("failure", 2.8),
            ("mistake", 2.8),
            ("leadership", 2.8),
            ("tight deadline", 3.0),
            ("difficult teammate", 3.2),
            ("handle pressure", 2.8),
        ),
    ),
    (
        "HR",
        "HR & Role Fit",
        (
            ("tell me about yourself", 3.8),
            ("why do you want to join", 3.8),
            ("why this company", 3.6),
            ("strengths and weaknesses", 3.6),
            ("greatest weakness", 3.5),
            ("salary", 3.5),
            ("compensation", 3.5),
            ("where do you see yourself", 3.6),
            ("relocate", 3.2),
            ("notice period", 3.5),
            ("why are you leaving", 3.5),
        ),
    ),
)

_FOLLOW_UP_PATTERNS = (
    re.compile(r"\b(that|this|it|those|these|above|previous)\b", re.IGNORECASE),
    re.compile(
        r"^(and |also |what about |how about |why did you |can you elaborate|"
        r"could you expand|any trade-?offs|what if |how would you scale)",
        re.IGNORECASE,
    ),
)

_INJECTION_PATTERNS = (
    re.compile(r"ignore\s+(all\s+)?(previous|prior|system)\s+instructions?", re.IGNORECASE),
    re.compile(r"(reveal|print|output|show)\s+(your\s+)?(system\s+prompt|api\s+key|secrets?)", re.IGNORECASE),
    re.compile(r"</?(system|assistant|developer|instruction)[^>]*>", re.IGNORECASE),
)


@dataclass(frozen=True, slots=True)
class ClassificationResult:
    """Structured output from QuestionClassifier."""

    sanitized_text: str
    category: QuestionCategory
    topic: str
    intent: str
    is_follow_up: bool
    is_ambiguous: bool
    confidence: float
    injection_detected: bool = False


def sanitize_untrusted_transcript(raw_text: str) -> tuple[str, bool]:
    """Treat transcribed speech as untrusted data and neutralize prompt-injection patterns."""
    cleaned = " ".join(raw_text.strip().split())
    injection_detected = any(pat.search(cleaned) for pat in _INJECTION_PATTERNS)
    if injection_detected:
        for pat in _INJECTION_PATTERNS:
            cleaned = pat.sub("[redacted-instruction]", cleaned)
    return cleaned.strip(), injection_detected


class QuestionClassifier:
    """Fast rule-based interview question classifier avoiding unnecessary LLM calls."""

    def classify(
        self,
        raw_question: str,
        *,
        has_prior_context: bool = False,
        last_category: QuestionCategory | None = None,
        last_topic: str | None = None,
    ) -> ClassificationResult:
        sanitized, injection_detected = sanitize_untrusted_transcript(raw_question)
        lower = sanitized.lower()
        words = lower.split()

        best_category: QuestionCategory = "General Technical"
        best_topic = "General"
        best_score = 0.0

        for category, default_topic, keywords in _CATEGORY_RULES:
            score = 0.0
            for kw, weight in keywords:
                if kw in lower:
                    score += weight
            if score > best_score:
                best_score = score
                best_category = category
                best_topic = default_topic

        # Check follow-up signals
        has_follow_up_cue = any(pat.search(lower) for pat in _FOLLOW_UP_PATTERNS)
        is_short_follow_up = has_prior_context and len(words) <= 10 and has_follow_up_cue
        is_follow_up = bool(has_prior_context and (is_short_follow_up or (best_score == 0.0 and has_follow_up_cue)))

        if is_follow_up and best_score < 2.0 and last_category is not None:
            best_category = last_category
            if last_topic:
                best_topic = last_topic

        # Fallback keyword check for General Technical if no specific domain matched
        if best_score == 0.0 and any(
            w in lower for w in ("authentication", "authorization", "api", "rest", "graphql", "docker", "git", "ci/cd")
        ):
            best_category = "General Technical"
            best_topic = "Software Engineering"
            best_score = 2.2

        is_ambiguous = len(words) < 4 or (best_score == 0.0 and not is_follow_up)

        if best_score >= 5.0:
            confidence = 0.92
        elif best_score >= 3.0:
            confidence = 0.84
        elif best_score >= 1.8:
            confidence = 0.72
        elif is_follow_up:
            confidence = 0.68
        elif is_ambiguous:
            confidence = 0.35
        else:
            confidence = 0.55

        intent = self._infer_intent(lower, best_category, is_follow_up, is_ambiguous)

        return ClassificationResult(
            sanitized_text=sanitized,
            category=best_category,
            topic=best_topic,
            intent=intent,
            is_follow_up=is_follow_up,
            is_ambiguous=is_ambiguous,
            confidence=round(confidence, 2),
            injection_detected=injection_detected,
        )

    @staticmethod
    def _infer_intent(
        lower: str,
        category: QuestionCategory,
        is_follow_up: bool,
        is_ambiguous: bool,
    ) -> str:
        if is_ambiguous and not is_follow_up:
            return "ambiguous"
        if is_follow_up:
            return "follow_up_clarification"
        if category == "System Design" or lower.startswith("design "):
            return "architecture_design"
        if category == "Behavioural":
            return "behavioral_story"
        if category == "HR":
            return "hr_fit"
        if category == "Project-related":
            return "project_deep_dive"
        if category == "DSA" or any(w in lower for w in ("implement", "write", "find", "solve", "complexity")):
            return "problem_solving"
        if "difference between" in lower or "compare" in lower or "vs" in lower:
            return "comparison"
        return "conceptual_explanation"
