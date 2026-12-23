"""Conservative Java contract fingerprints, independent of method implementation."""

import hashlib
import re

# Keep declarations and punctuation, discard comments and literal contents.
LEXICAL = re.compile(
    r'//[^\n]*|/\*.*?\*/|""".*?"""|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'', re.DOTALL
)
DECLARATION = re.compile(r"\b(?:public|protected)\s+[^{};=]+(?=[{;=])")
TYPE = re.compile(r"\b(?:interface|record|enum)\s+[A-Za-z_$][\w$]*[^{}]*\{")


def _surface(source):
    def literal(match):
        return (
            " "
            if match[0].startswith(("//", "/*"))
            else "literal_" + hashlib.sha256(match[0].encode()).hexdigest()
        )

    code = LEXICAL.sub(literal, source)
    declarations = set()
    for match in DECLARATION.finditer(code):
        text = " ".join(match[0].split())
        # Public type method bodies are excluded by stopping at the opening brace.
        declarations.add(text)
    for match in re.finditer(
        r"\b(?:public|protected)\s+(?=[^;{}]*\bstatic\b)(?=[^;{}]*\bfinal\b)[^;{}]+;",
        code,
    ):
        declarations.add(" ".join(match[0].split()))
    for match in TYPE.finditer(code):
        start, depth, end = match.end(), 1, match.end()
        while end < len(code) and depth:
            depth += (code[end] == "{") - (code[end] == "}")
            end += 1
        declarations.add(" ".join(match[0][:-1].split()))
        body = code[start : end - 1]
        depth, member_start = 0, 0
        for index, char in enumerate(body):
            if char in "{;" and depth == 0:
                header = " ".join(body[member_start:index].split())
                if header:
                    declarations.add(header)
                if char == ";":
                    member_start = index + 1
            if char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
                if depth == 0:
                    member_start = index + 1
    return declarations


def public_change(path, old, new):
    """True when a Java public/protected contract changes or a type disappears."""
    if not path.endswith(".java") or "/test/" in "/" + path:
        return False
    return _surface(old) != _surface(new)


def simple_rename(path, before, after):
    """Only a single renamed declaration with a byte-identical implementation."""
    if not path.endswith(".java") or not before or not after:
        return None
    decl = re.compile(r"\b(?:public|protected)\s+[\w.$<>[\],? \t]+?\s+(\w+)\s*\(")
    old = decl.finditer(LEXICAL.sub(lambda m: " " * len(m[0]), before))
    names = {
        m.start(1): m[1]
        for m in decl.finditer(LEXICAL.sub(lambda m: " " * len(m[0]), after))
    }
    for m in old:
        name = names.get(m.start(1))
        if (
            name
            and name != m[1]
            and before[: m.start(1)] + name + before[m.end(1) :] == after
        ):
            return path.rsplit("/", 1)[-1][:-5], m[1], name
    return None


def renamed_calls(source, renames):
    """Normalize direct construction only, leaving strings and unknown receivers intact."""
    for cls, old, new in renames:
        identifier = re.compile(
            r"\bnew\s+"
            + re.escape(cls)
            + r"\s*\([^()]*\)\s*\.\s*("
            + re.escape(old)
            + r")(?=\s*\()"
        )
        text = LEXICAL.sub(lambda m: " " * len(m[0]), source)
        for m in reversed(list(identifier.finditer(text))):
            source = source[: m.start(1)] + new + source[m.end(1) :]
    return source
