"""Validate reference integrity, not scientific entailment."""
import re

from contracts.backend_ports import Context, Draft, ValidationResult

MARKER = re.compile(r"\[(\d+)\]")


class CitationValidator:
    def validate(self, draft: Draft, context: Context) -> ValidationResult:
        answer = draft.answer.strip()
        numbers = tuple(dict.fromkeys(int(n) for n in MARKER.findall(answer)))
        if (draft.insufficient_evidence or not answer or not numbers
                or any(n < 1 or n > len(context.evidence) for n in numbers)):
            return ValidationResult(accepted=False)
        return ValidationResult(True, answer, numbers)
