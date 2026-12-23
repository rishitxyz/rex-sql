"""Reflow common SQL clauses while keeping the original tokens intact."""
import re


# Keep strings, quoted names, bind variables and comments opaque. Only change
# whitespace between tokens, never the spelling or case of a token.
TOKEN = re.compile(
    r"""(?P<space>\s+)|(?P<line>--[^\r\n]*|\#[^\r\n]*)"""
    r"""|(?P<block>/\*)|(?P<dollar>\$(?:[A-Za-z_]\w*)?\$)"""
    r"""|(?P<quote>'''|\"\"\"|['"`\[])"""
    r"""|(?P<word>[\w$:.@]+)|(?P<other>.)"""
)
COMMENT = re.compile(r"/\*|\*/")
CLAUSES = {
    "SELECT", "FROM", "WHERE", "HAVING", "LIMIT", "OFFSET", "RETURNING",
    "VALUES", "SET", "UNION", "EXCEPT", "INTERSECT", "QUALIFY", "WINDOW",
    "INSERT", "UPDATE", "DELETE", "FETCH", "WITH",
}
JOIN = {"LEFT", "RIGHT", "INNER", "OUTER", "FULL", "CROSS", "NATURAL"}


def tokens(sql):
    pos = 0
    while pos < len(sql):
        match = TOKEN.match(sql, pos)
        kind, value = match.lastgroup, match[0]
        start, pos = pos, match.end()
        if kind == "space":
            continue
        if kind == "block":
            depth = 1
            while depth:
                delimiter = COMMENT.search(sql, pos)
                if not delimiter:
                    raise ValueError("Unclosed comment")
                depth += 1 if delimiter[0] == "/*" else -1
                pos = delimiter.end()
        elif kind == "dollar":
            pos = sql.index(value, pos) + len(value)
        elif kind == "quote":
            end = "]" if value == "[" else value
            while True:
                if pos >= len(sql):
                    raise ValueError("Unclosed quote")
                if sql.startswith(end, pos):
                    pos += len(end)
                    if not sql.startswith(end, pos):
                        break
                    pos += len(end)
                elif sql[pos] == "\\":
                    pos += 2
                else:
                    pos += 1
        yield kind, sql[start:pos], start


def format_sql(sql):
    """Return a display version, falling back to the input on ambiguous syntax."""
    try:
        parts = list(tokens(sql))
    except ValueError:
        return sql
    out = []
    stack = []
    indent = 0
    clause = prev = ""
    last = 0
    between = False
    after_comment = False
    for i, (kind, text, start) in enumerate(parts):
        word = text.upper() if kind == "word" else text
        following = parts[i + 1][1].upper() if i + 1 < len(parts) else ""
        gap = sql[last:start]
        last = start + len(text)
        level = indent
        newline = after_comment or prev == ";"
        nested = bool(stack) and not stack[-1][0]
        list_item = (not nested and clause in ("SELECT", "RETURNING", "SET")
                     and prev in ("SELECT", "DISTINCT", "RETURNING", "SET", ",")
                     and word not in ("ALL", "DISTINCT", "ON"))

        if word == ")":
            if not stack:
                return sql
            subquery, clause, between, indent, level = stack.pop()
            if subquery:
                newline = True
        elif word == "(":
            if list_item:
                level, newline = indent + 1, True
            subquery = following in ("SELECT", "WITH")
            stack.append((subquery, clause, between, indent, level))
            if subquery:
                indent = level + 1
                clause = ""
        elif not nested:
            join_start = word in JOIN and following in ("JOIN", "OUTER")
            if word == "OUTER" and prev in JOIN:
                join_start = False
            start = word in CLAUSES and not (word == "FROM" and prev in ("DISTINCT", "DELETE"))
            if (start or (word in ("GROUP", "ORDER") and following == "BY")
                    or join_start or (word == "JOIN" and prev not in JOIN)):
                clause, between = word, False
                newline = True
            elif word == "ON" and prev != "DISTINCT":
                clause, level, newline = word, indent + 1, True
            elif word == "BETWEEN":
                between = True
            elif word == "AND" and between:
                between = False
            elif word in ("AND", "OR") and clause in ("WHERE", "HAVING", "ON"):
                level, newline = indent + 1, True
            elif list_item:
                level, newline = indent + 1, True
            elif prev == "," and clause == "WITH":
                newline = True

        if kind in ("line", "block") and "\n" in gap:
            newline = True
        if out:
            if newline:
                out.append("\n" + "  " * min(level, 24))
            elif "\n" in gap and kind == "quote":
                out.append("\n" + "  " * min(indent, 24))
            elif gap or prev == ",":
                out.append(" ")
        out.append(text)
        after_comment = kind == "line"
        prev = word
    return sql if stack else "".join(out)
