"""Normalize and validate citation references, not scientific entailment."""
import re

from contracts.backend_ports import Context, Draft, ValidationResult

MARKER = re.compile(r"\[(\d+)\]")
# Any bracket beginning with a signed/unsigned number is a citation candidate.
CANDIDATE = re.compile(r"\[\s*[+-]?\d[^\[\]\n]*\]")
ITEM = re.compile(r"\s*([0-9]{1,3})(?:\s*[-–—]\s*([0-9]{1,3}))?\s*")


def normalize_citations(answer: str, evidence_count: int) -> str:
    """Convert [2, 4-5] to [2][4][5]; reject invalid or malformed markers."""
    def replace(match):
        numbers = []
        for item in match.group()[1:-1].split(','):
            parsed = ITEM.fullmatch(item)
            if parsed is None:
                raise ValueError('Malformed citation.')
            first = int(parsed[1])
            last = int(parsed[2]) if parsed[2] else first
            if not 1 <= first <= last <= evidence_count:
                raise ValueError('Citation outside supplied evidence.')
            numbers.extend(range(first, last + 1))
        return ''.join(f'[{n}]' for n in numbers)

    normalized = CANDIDATE.sub(replace, answer)
    # Unclosed numeric citation candidates must not survive normalization.
    if re.search(r'\[\s*[+-]?\d', MARKER.sub('', normalized)):
        raise ValueError('Unclosed or malformed citation.')
    return normalized


class CitationValidator:
    def validate(self, draft: Draft, context: Context) -> ValidationResult:
        if draft.insufficient_evidence:
            return ValidationResult(accepted=False)
        try:
            answer = normalize_citations(draft.answer.strip(), len(context.evidence))
        except ValueError:
            return ValidationResult(accepted=False)
        numbers = tuple(dict.fromkeys(int(n) for n in MARKER.findall(answer)))
        if not answer or not numbers:
            return ValidationResult(accepted=False)
        return ValidationResult(True, answer, numbers)
