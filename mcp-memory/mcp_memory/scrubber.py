"""Best-effort credential removal. Not a complete PII detector."""
import re


def _assignment(match):
    value = match.group(2).strip('"\'')
    return match.group(0) if re.fullmatch(r'\[REDACTED_[A-Z_]+\]', value) else match.group(1) + '[REDACTED_SECRET]'

PATTERNS = [
    (re.compile(r'-----BEGIN [^-\r\n]*PRIVATE KEY-----.*?-----END [^-\r\n]*PRIVATE KEY-----', re.S), '[REDACTED_PRIVATE_KEY]'),
    (re.compile(r'\b(?:gh[pousr]_[A-Za-z0-9_]{20,}|github_pat_[A-Za-z0-9_]{20,})'), '[REDACTED_GITHUB_TOKEN]'),
    (re.compile(r'\bglpat-[A-Za-z0-9_-]{20,}'), '[REDACTED_GITLAB_TOKEN]'),
    (re.compile(r'\bAIza[0-9A-Za-z_-]{30,}'), '[REDACTED_GOOGLE_API_KEY]'),
    (re.compile(r'\bsk-ant-[A-Za-z0-9_\-]{30,}\b'), '[REDACTED_ANTHROPIC_KEY]'),
    (re.compile(r'\bsk-(?:proj-|svcacct-)?[A-Za-z0-9_-]{20,}'), '[REDACTED_OPENAI_KEY]'),
    (re.compile(r'\bAKIA[0-9A-Z]{16}\b'), '[REDACTED_AWS_KEY]'),
    (re.compile(r'\bhf_[A-Za-z0-9]{30,}\b'), '[REDACTED_HF_TOKEN]'),
    (re.compile(r'\bxox[baprs]-[A-Za-z0-9-]{10,}\b'), '[REDACTED_SLACK_TOKEN]'),
    (re.compile(r'\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b'), '[REDACTED_JWT_TOKEN]'),
    (re.compile(r'(?i)\bBearer\s+[^\s"\'<>]+'), 'Bearer [REDACTED_BEARER_TOKEN]'),
    (re.compile(r'(?i)\b(?:postgres(?:ql)?|mysql|mongodb(?:\+srv)?|https?)://[^\s/:]+:[^\s/@]+@'), '[REDACTED_CREDENTIALS_URL]@'),
    (re.compile(r'''(?ix)(["']?\b(?:api[_-]?key|secret|access[_-]?token|refresh[_-]?token|token|password|passwd|authorization|auth)\b["']?\s*[:=]\s*)("[^"\r\n]*"|'[^'\r\n]*'|[^\s,;}]+)'''), _assignment),
]


def scrub_text(text: str) -> str:
    if not text:
        return text
    for pattern, replacement in PATTERNS:
        text = pattern.sub(replacement, text)
    return text


def scrub_value(value):
    if isinstance(value, str):
        return scrub_text(value)
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            if re.fullmatch(r'(?i)(api[_-]?key|secret|.*token|password|passwd|authorization|auth)', str(key)):
                result[str(key)] = '[REDACTED_SECRET]'
            else:
                result[str(key)] = scrub_value(item)
        return result
    if isinstance(value, (list, tuple)):
        return [scrub_value(item) for item in value]
    return value
