# Rex SQL

Show a query beside Claude Code or Codex in [Rex](https://www.superlogical.com/rex) on macOS. Press **⌘⇧J** in the agent pane to copy the query. Each agent terminal gets its own SQL pane. Revisions replace the query and keep focus in the conversation.

Rex SQL displays text. It never connects to a database or runs SQL.

## Install

Use Python 3.9 or later and the Rex CLI. [Rex Server 1.1.0-preview.2](https://www.superlogical.com/rex/changelog?platform=server) supports the native Lua block. Local Rex Server 1.0 uses a terminal viewer with the same controls.

From this checkout, link the launcher and Rex modules. Keep the checkout in place.

```sh
mkdir -p ~/.local/bin ~/.config/rex
ln -s "$PWD/rex-sql" ~/.local/bin/rex-sql
ln -s "$PWD/plugin" ~/.config/rex/rex-sql
ln -s "$PWD/config.lua" ~/.config/rex/rex-sql-config.lua
```

Add these lines to `~/.config/rex/init.lua`. Change the binding if you already use this shortcut.

```lua
require("rex-sql-config")
rex.bind("cmd+shift+j", "copy_sql")
rex.bind("cmd+shift+l", "pick_sql")
```

Run `rex config check`, then `rex config reload`. On Rex Server 1.1, `rex block types` should list `xyz.rishit.sql`.

## Try it

From a Rex terminal, run:

```sh
~/.local/bin/rex-sql open <<'SQL'
SELECT id, email, created_at
FROM users
ORDER BY created_at DESC
LIMIT 25;
SQL
```

Try **Copy SQL Query** in the Rex command palette or press **⌘⇧J** from the originating terminal. In the SQL pane, press `y` to copy, `j` or `k` to scroll, `g` or `G` to jump to the first or last line, and `q` to close.

Press `f` in the SQL pane to reformat the query. Press `f` again to restore the original. The footer shows the next action: **f Format** or **f Original**. The setting applies to the whole batch until you open new SQL. All copy commands use the selected format.

The built-in formatter changes spacing and line breaks around common SQL clauses. It preserves keyword case and runs locally. For dialect-specific syntax or scripts that depend on whitespace, use the original view.

From the originating terminal, `rex-sql status` prints the block IDs, `rex-sql copy` requests a copy, and `rex-sql close` dismisses the pane.

## Browse multiple queries

Ask your agent for several queries or send them together with `open --batch`. Start each query with a numbered SQL comment in column one. Give each query a title and number them consecutively from 1.

```sh
rex-sql open --batch <<'SQL'
-- 1. Total users
SELECT COUNT(*) FROM users;

-- 2. Active users
SELECT * FROM users WHERE active = true;
SQL
```

The pane shows one query at a time. Use **←** and **→** to browse. Each direction wraps around at the end of the list.

Press **⌘⇧L** in either pane or choose **Pick SQL Query…** in the Rex command palette. Search by title or number, then press **Return** to jump to a query. **Esc** cancels. Rex can show this picker on other connected clients, so it receives only numbered titles and a marker for the current query. Keep sensitive data out of titles.

| In the SQL pane | From the agent pane | Clipboard contents |
| --- | --- | --- |
| `y` | **⌘⇧J** or `rex-sql copy` | The current query, including its own comments and excluding its numbered title |
| `Y` | `rex-sql copy --all` | Every query in order, with numbered titles and a blank line between queries |

Batch mode reserves lines such as `-- 2. Active users` for query boundaries. Include any statement terminators you need. For a script you want to copy exactly as written, use `open` without `--batch` and keep the original view.

## Set up agents

Link the skill for each agent you use.

```sh
mkdir -p ~/.claude/skills ~/.codex/skills
ln -s "$PWD/skills/rex-sql" ~/.claude/skills/rex-sql
ln -s "$PWD/skills/rex-sql" ~/.codex/skills/rex-sql
```

Add this rule to `~/.claude/CLAUDE.md` for Claude Code and `~/.codex/AGENTS.md` for Codex:

> When delivering SQL for the user to copy or run, including revisions, first run `test -n "$REX_BLOCK" && "$HOME/.local/bin/rex-sql" check` in the agent's shell. Load `rex-sql` only on success. Otherwise give a fenced SQL block. Skip this for internal queries, code edits, and requests for inline SQL.

Start a new agent session in Rex. Ask for a query, then ask the agent to change the sort order. The same SQL pane should update.

## Query handling

`open` accepts UTF-8 on standard input up to 256 KiB for the whole input. A quoted heredoc preserves shell characters and adds a final newline. Batch mode removes surrounding line breaks from each query. The original view preserves internal line breaks and tabs when you copy.

The viewer holds the current set of queries in memory. The launcher stores pane IDs and local sockets under `~/Library/Caches/rex-sql`. Rex, your agent, shell history, and clipboard managers can retain displayed or copied text. Use placeholders for credentials.

## Test

`python3 test_sql.py` starts isolated local servers and checks Rex clipboard events. To select a particular version, set `REX_TEST_BIN` to the absolute path of its `rex` executable.
