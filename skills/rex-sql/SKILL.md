---
name: rex-sql
description: Use only after rex-sql check succeeds in the agent's current shell. Show SQL the user will copy or run in a separate Rex pane, including revisions. Skip internal queries, code edits, explanations without a query, and requests for inline output.
---

# Rex SQL

Send the complete query to `rex-sql open` in the same shell environment. Use `$HOME/.local/bin/rex-sql` if needed. Use a quoted heredoc with a delimiter absent from the SQL so the shell preserves dollar signs, quotes, and backticks.

```sh
rex-sql open <<'REX_SQL_END'
SELECT id, created_at
FROM orders
ORDER BY created_at DESC
LIMIT 10;
REX_SQL_END
```

Send only SQL and SQL comments. Use placeholders for secrets. Never run the query or change the clipboard to show it. For multiple queries in one answer, send them together with SQL comments as labels. Each `open` replaces the previous contents for this terminal.

On success, the command prints the SQL block ID. Briefly explain the query and tell the user they can press `y` in the SQL pane to copy. Keep important warnings in the conversation. On failure, include the query in a fenced `sql` block and briefly report the issue. Never switch to a different terminal or set `REX_BLOCK` yourself.

Use `rex-sql close` if the user asks to dismiss the pane. Use `rex-sql copy` only on an explicit request to copy.
