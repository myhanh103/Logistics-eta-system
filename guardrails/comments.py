import ast
import io
import re
import tokenize
from pathlib import Path

PYTHON_DIRECTIVE = re.compile(r"^#\s*(noqa(:\s*[A-Z]+\d+(,\s*[A-Z]+\d+)*)?|type:\s*ignore(\[[\w, -]+\])?|pragma:\s*no cover)\s*$")
SCRIPT_DIRECTIVE = re.compile(
    r"^(//|/\*)\s*(eslint-(disable|enable)[\w-]*(\s+[\w/@-]+(,\s*[\w/@-]+)*)?|prettier-ignore|global\s+[\w, :]+)\s*(\*/)?\s*$")
BLOCKS = ("body", "orelse", "finalbody")
HEREDOC = re.compile(r"<<-?\s*[\"']?(\w+)[\"']?[^\n]*\n.*?^\s*\1\s*$", re.S | re.M)
HASH_LANGUAGES = {".yml", ".yaml", ".sh", ".toml", ".ini", ".cfg", ".Dockerfile"}
SOURCE_SUFFIXES = {".py", ".js", ".css", ".html", ".ps1", ".lua"} | HASH_LANGUAGES
REGEX_PRECEDENT = set("(,=:[!&|?{};+-*%~^<>") | {""}


def python_comments(text):
    found = []
    for token in tokenize.generate_tokens(io.StringIO(text).readline):
        shebang = token.start == (1, 0) and token.string.startswith("#!")
        if token.type == tokenize.COMMENT and not shebang and not PYTHON_DIRECTIVE.match(token.string):
            found.append(token.start[0])
    for node in ast.walk(ast.parse(text)):
        for block in (getattr(node, name, None) for name in BLOCKS):
            found += [s.lineno for s in block if _is_loose_text(s)] if isinstance(block, list) else []
    return sorted(set(found))


def _is_loose_text(statement):
    value = statement.value if isinstance(statement, ast.Expr) else None
    return isinstance(value, ast.JoinedStr) or isinstance(value, ast.Constant) and isinstance(value.value, str)


def javascript_comments(text):
    found, index, line, previous, templates = [], 0, 1, "", []
    while index < len(text):
        char, pair = text[index], text[index:index + 2]
        if char == "\n":
            line += 1
        elif pair in ("//", "/*"):
            end = text.find("\n" if pair == "//" else "*/", index)
            end = len(text) if end < 0 else end + (0 if pair == "//" else 2)
            if not SCRIPT_DIRECTIVE.match(text[index:end]):
                found.append(line)
            line += text.count("\n", index, end)
            index = end
            continue
        elif char in "\"'":
            index = _skip_quoted(text, index, char)
            previous = char
            continue
        elif char == "/" and _starts_regex(text, index, previous):
            index = _skip_regex(text, index)
            previous = "/"
            continue
        elif char == "`" or (char == "}" and templates and templates[-1] == 0):
            if char == "}":
                templates.pop()
            index, opened, newlines = _skip_template(text, index + 1)
            line += newlines
            if opened:
                templates.append(0)
            previous = "" if opened else "`"
            continue
        elif templates and char in "{}":
            templates[-1] += 1 if char == "{" else -1
        if not char.isspace():
            previous = char
        index += 1
    return found


def _starts_regex(text, index, previous):
    word = re.search(r"\b(return|typeof|case|in|of)\s*$", text[max(0, index - 12):index])
    return previous in REGEX_PRECEDENT or bool(word)


def _skip_quoted(text, index, quote):
    index += 1
    while index < len(text) and text[index] != quote:
        index += 2 if text[index] == "\\" else 1
    return index + 1


def _skip_regex(text, index):
    index, bracket = index + 1, False
    while index < len(text) and (bracket or text[index] != "/"):
        if text[index] == "\\":
            index += 1
        elif text[index] in "[]":
            bracket = text[index] == "["
        index += 1
    return index + 1


def _skip_template(text, index):
    start = index
    while index < len(text):
        if text[index] == "\\":
            index += 2
        elif text[index] == "`":
            return index + 1, False, text.count("\n", start, index)
        elif text[index:index + 2] == "${":
            return index + 2, True, text.count("\n", start, index)
        else:
            index += 1
    return index, False, text.count("\n", start, index)


def _matches(text, pattern):
    return [text.count("\n", 0, match.start()) + 1 for match in re.finditer(pattern, text, re.S | re.M)]


def _without_strings(text):
    return re.sub(r"\"[^\"\n]*\"|'[^'\n]*'", "", text)


def _embedded(text, tag, finder):
    found = []
    for match in re.finditer(rf"<{tag}\b[^>]*>(.*?)</{tag}>", text, re.S | re.I):
        found += [text.count("\n", 0, match.start(1)) + line for line in finder(match[1])]
    return found


def hash_comments(text):
    text = HEREDOC.sub(lambda match: "\n" * match[0].count("\n"), text)
    lines = _matches(text, r"<#")
    for number, line in enumerate(text.splitlines(), 1):
        stripped = line.lstrip("\ufeff \t")
        if stripped.startswith("#") and not stripped.startswith(("#!", "#>")):
            lines.append(number)
        elif re.search(r"\s#", _without_strings(line)):
            lines.append(number)
    return lines


def suffix_of(path):
    return ".Dockerfile" if path.name.endswith("Dockerfile") else path.suffix


def find_comments(path: Path):
    suffix = suffix_of(path)
    if suffix not in SOURCE_SUFFIXES:
        return []
    text = path.read_text(encoding="utf-8-sig")
    if suffix == ".py":
        return python_comments(text)
    if suffix == ".js":
        return javascript_comments(text)
    if suffix == ".css":
        return _matches(_without_strings(text), r"/\*")
    if suffix == ".html":
        return sorted(_matches(text, r"<!--") + _embedded(text, "script", javascript_comments)
                      + _embedded(text, "style", lambda css: _matches(_without_strings(css), r"/\*")))
    if suffix == ".lua":
        return _matches(_without_strings(text), r"--")
    return hash_comments(text)
