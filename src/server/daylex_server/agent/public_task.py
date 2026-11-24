"""Reviewed semantic codes permitted to leave this host."""

from enum import StrEnum


class Goal(StrEnum):
    ANSWER = "answer"
    CLARIFY = "clarify"
    SUMMARIZE = "summarize"
    COMPARE = "compare"
    CALCULATE = "calculate"
    DRAFT = "draft"
    REVISE = "revise"
    ORGANIZE = "organize"
    EXPORT = "export"
    RESEARCH = "research"


class Action(StrEnum):
    EXTRACT = "extract_constraints"
    COMPARE = "compare_material"
    CALCULATE = "check_calculations"
    OUTLINE = "outline_deliverables"
    SEARCH = "search_local_library"
    MATRIX = "compare_reference_documents"
    CHECKLIST = "review_document_checklist"
    DELIVER = "deliver"
