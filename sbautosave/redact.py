"""Secret masking before writing to the vault and before sending text to the model."""
import re

MASK = "[redacted]"

_KEYS = (r"password|passwd|pwd|пароль|secret|token|api[_-]?key|access[_-]?key|secret[_-]?key|"
         r"private[_-]?key|client[_-]?secret|auth[_-]?token|access[_-]?token")

# Order matters: large blocks first, then smaller patterns.
_RULES: list[tuple[re.Pattern, str]] = [
    (re.compile(r"-----BEGIN [A-Z0-9 ]*KEY-----.*?-----END [A-Z0-9 ]*KEY-----", re.S), MASK),
    (re.compile(r"(\b[a-zA-Z][a-zA-Z0-9+.-]*://)[^\s/:@]+:[^\s/@]+@"), rf"\1{MASK}@"),
    (re.compile(r"(?i)(authorization[ \t]*:[ \t]*)(?:(?:bearer|basic|token)[ \t]+)?[^\s'\"]+"), rf"\1{MASK}"),
    (re.compile(r"(?i)\b(bearer[ \t]+)[\w.~+/=-]{8,}"), rf"\1{MASK}"),
    (re.compile(r"(\b(?:mysql|mysqldump|mariadb|mysqladmin)\b[^\n]*?[ \t]-p)([^\s'\"]+)"), rf"\1{MASK}"),
    (re.compile(r"(--password(?:=|[ \t]+))(?!-)([^\s'\"]+)"), rf"\1{MASK}"),
    # Key with any prefix (DB_PASSWORD, PGPASSWORD), quoted or not: key=v, key: v, "key": "v"
    (re.compile(rf"(?i)((?<![A-Za-z0-9])[A-Za-z0-9_-]*?(?:{_KEYS})[\"']?[ \t]*[:=][ \t]*)"
                r"(\"[^\"\n]*\"|'[^'\n]*'|[^\s,;}'\"]+)"), rf"\1{MASK}"),
    (re.compile(r"\beyJ[\w-]{5,}\.eyJ[\w-]{5,}\.[\w-]{10,}"), MASK),
    (re.compile(r"\bsk-(?!ecdsa|ed25519|ssh)[A-Za-z0-9_-]{16,}"), MASK),
    # Stripe-like payment tokens: prefix[_word]_ + 14+ mixed-case characters
    (re.compile(r"\b(?:card|ba|pm|tok|cus|acct|src|pi|seti|sub|ch)_(?:[a-z]+_)?"
                r"(?=[A-Za-z0-9]*[A-Z])(?=[A-Za-z0-9]*[a-z0-9])[A-Za-z0-9]{14,}\b"), MASK),
    (re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}"), MASK),
    (re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}"), MASK),
    (re.compile(r"(?<![\w.+-])(?!(?:git|noreply)@)(?![\w.+-]*@openssh\.com)"
                r"[\w.+-]+@[\w-]+(?:\.[\w-]+)*\.[A-Za-z]{2,}"), MASK),
    (re.compile(r"\b[0-9a-fA-F]{40,}\b"), MASK),
    (re.compile(r"(?=[A-Za-z0-9+_-]*\d)(?=[A-Za-z0-9+_-]*[A-Z])(?=[A-Za-z0-9+_-]*[a-z])"
                r"\b[A-Za-z0-9+_-]{40,}={0,2}"), MASK),
]


def redact(text: str) -> str:
    for rx, repl in _RULES:
        text = rx.sub(repl, text)
    return text
