import re

EXEMPT = {"AGENTS.md"}
RULES = (
    (re.compile(r"\b(?i:Claude|ChatGPT|GPT-\d|Copilot|Antigravity|Gemini|Anthropic|OpenAI|LLM)\b|\bAI\b"),
     "nêu tên công cụ sinh nội dung"),
    (re.compile(r"(?<![/\w])(?<!TLS )(?<!OAuth )(?<!HTTP )(?<!SSL )(?<!IP)[vV]\d+(\.\d+)?\b(?!/)"), "dùng nhãn phiên bản để đặt tên nội dung"),
    (re.compile(r"\bcommit\b(?<!được commit)(?<!dịch commit)|\bPR\s*#\d+|(?<![\w/-])[0-9a-f]{7,40}(?![\w-])(?=.*\bcommit)", re.I), "nhắc lịch sử lưu mã"),
)


def check_document(path):
    if path.name in EXEMPT:
        return []
    problems, fenced = [], False
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if line.lstrip().startswith("```"):
            fenced = not fenced
            continue
        text = re.sub(r"`[^`]*`|\]\([^)]*\)|https?://\S+", "", line)
        if fenced:
            continue
        for pattern, reason in RULES:
            if pattern.search(text):
                problems.append((number, reason))
    return problems
