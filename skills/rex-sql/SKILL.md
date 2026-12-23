---
name: rex-sql
description: Use only after rex-sql check succeeds in the agent's current shell. Show a SQL query or a group of individually copyable queries in one Rex pane, including revisions. Skip internal queries, code edits, explanations without a query, and requests for inline output.
---

# Rex SQL

Use the same shell environment and a quoted heredoc with a delimiter absent from the SQL. This preserves dollar signs, quotes, and backticks. Use `$HOME/.local/bin/rex-sql` if needed.

For one query or a script the user should run as a unit, use `rex-sql open`.

```sh
rex-sql open <<'REX_SQL_END'
SELECT id, created_at
FROM orders
ORDER BY created_at DESC
LIMIT 10;
REX_SQL_END
```

For two or more independently useful queries, call `rex-sql open --batch` **once** with the entire set. Start each query with a short numbered title at the beginning of a line, starting at `-- 1.` and counting up without gaps. Reserve this format for boundaries. Keep SQL comments that belong to a query below its title. Include statement terminators so users can paste the entire batch.

```sh
rex-sql open --batch <<'REX_SQL_END'
-- 1. Total users
SELECT COUNT(*) FROM users;

-- 2. Active users
SELECT * FROM users WHERE active = true;
REX_SQL_END
```

Each `open` replaces the contents of this terminal's SQL pane. For revisions to a batch, resend the full updated batch unless the user asks for a single query. Send only SQL and SQL comments. Use placeholders for secrets. Never run the query or change the clipboard to show it.

On success, the command prints the SQL block ID. Briefly explain the result. Press `f` in the SQL pane to switch between formatted and original SQL. Copies use the displayed format. For a batch, mention **Pick SQL Query…** in the Rex command palette or `←` and `→` to browse, `y` to copy the current query, and `Y` to copy all with titles. Rex may show titles on other connected clients, so keep sensitive values out of them. For one query, mention `y` to copy. Keep important warnings in the conversation. On failure, include the SQL in a fenced `sql` block and briefly report the issue. Never switch to a different terminal or set `REX_BLOCK` yourself.

Use `rex-sql close` if the user asks to dismiss the pane. Only on an explicit clipboard request, use `rex-sql copy` for the current query or `rex-sql copy --all` for the whole batch.
