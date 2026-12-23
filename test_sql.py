"""Run against a disposable Rex server with no attached Rex.app client."""
import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import unittest
from sql_layout import format_sql

ROOT = Path(__file__).resolve().parent
REX = Path(os.environ.get("REX_TEST_BIN") or shutil.which("rex")).absolute()
SQL = "SELECT 'café', '東京', '$HOME', 42\nFROM orders\nWHERE id > 10;\n"


class FormatSQL(unittest.TestCase):
    def test_clause_layout(self):
        raw = ("SELECT u.name, SUM(o.amount) AS spent FROM users u LEFT JOIN orders o "
               "ON o.user_id = u.id WHERE o.amount BETWEEN 1 AND 5 AND u.active "
               "GROUP BY u.name ORDER BY spent DESC;")
        formatted = """SELECT
  u.name,
  SUM(o.amount) AS spent
FROM users u
LEFT JOIN orders o
  ON o.user_id = u.id
WHERE o.amount BETWEEN 1 AND 5
  AND u.active
GROUP BY u.name
ORDER BY spent DESC;"""
        self.assertEqual(format_sql(raw), formatted)
        self.assertEqual(format_sql(formatted), formatted)

    def test_protected_text(self):
        fragments = ["'it''s  FROM,  x'", '"order by"', "`select  1`", "[foo bar]",
                     "$txt$abc\n  SELECT x FROM y;$txt$", "/* x /* inner */  WHERE */",
                     ":foo", "$1", "COUNT(DISTINCT a)", "line -- FROM x\n"]
        raw = "SELECT " + ", ".join(fragments) + "FROM t WHERE a IS DISTINCT FROM b;"
        formatted = format_sql(raw)
        for part in fragments:
            self.assertIn(part, formatted)
        self.assertIn("WHERE a IS DISTINCT FROM b", formatted)
        self.assertIn("\n  SELECT", format_sql("WITH t AS (SELECT id FROM users) SELECT * FROM t;"))
        for bad in ["SELECT 'abc", "SELECT /* oops", "SELECT $$oops", "SELECT (a FROM u"]:
            self.assertEqual(format_sql(bad), bad)


class RexSQL(unittest.TestCase):
    def setUp(self):
        # Rex's plugin socket must fit Darwin's 103-byte path limit.
        temp = tempfile.TemporaryDirectory(prefix=".rexsql-", dir=Path.home())
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        (self.home / "rex-sql").symlink_to(ROOT / "plugin")
        (self.home / "rex-sql-config.lua").symlink_to(ROOT / "config.lua")
        (self.home / ".local/bin").mkdir(parents=True)
        (self.home / ".local/bin/rex-sql").symlink_to(ROOT / "rex-sql")
        config = self.home / "init.lua"
        config.write_text('require("rex-sql-config")\nrex.bind("cmd+shift+j", "copy_sql")\n'
                          'rex.bind("cmd+shift+l", "pick_sql")\n')
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("REX_")}
        self.env.update(HOME=temp.name, PATH=f'{REX.parent}:{os.environ["PATH"]}',
                        REX_SERVER=f"unix://{temp.name}/s")
        self.log = self.enter_file("log")
        server = subprocess.Popen(
            [REX, "server", "run", "--config", config, "--listen", self.env["REX_SERVER"],
             "--state-dir", self.home / "state", "--restore=false"],
            env=self.env, stderr=self.log,
        )
        self.addCleanup(self.stop, server)
        self.wait(lambda: (self.home / "s").is_socket() or server.poll() is not None)
        self.assertIsNone(server.poll(), (self.home / "log").read_text())
        self.native = not self.rex("version").startswith("rex 1.0.")
        self.session = self.rex("new", "test", "--shell=none", "--", "/bin/cat")
        self.anchor = self.focus()
        self.events = self.enter_file("events")
        watcher = subprocess.Popen([REX, "--autostart=false", "events", "-s", self.session, "--json"],
                                   env=self.env, stdout=self.events, stderr=self.log)
        self.addCleanup(self.stop, watcher)

    def enter_file(self, name):
        file = (self.home / name).open("w")
        self.addCleanup(file.close)
        return file

    @staticmethod
    def stop(process):
        if process.poll() is None:
            process.terminate()
        process.wait(timeout=5)

    def wait(self, condition):
        deadline = time.monotonic() + 4
        while not condition():
            if time.monotonic() > deadline:
                self.fail("Timed out. " + (self.home / "log").read_text()[-1200:])
            time.sleep(0.04)

    def rex(self, *args):
        result = subprocess.run([REX, "--autostart=false", *args], env=self.env,
                                capture_output=True, text=True, timeout=8)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.strip()

    def focus(self):
        return json.loads(self.rex("block", "inspect", "-s", self.session, "--json"))["block"]["block_id"]

    def cli(self, command, sql="", anchor=None, fail=False):
        env = dict(self.env, REX_BLOCK=self.anchor if anchor is None else anchor)
        result = subprocess.run([ROOT / "rex-sql", *command.split()], input=sql, text=True,
                                capture_output=True, env=env, timeout=12)
        self.assertEqual(result.returncode != 0, fail, result.stderr)
        return result.stdout.strip()

    def copies(self):
        events = (self.home / "events").read_text().splitlines()
        return [json.loads(line)["payload"]["event"]["payload"]["payload"]["text"]
                for line in events if '"clipboard_written"' in line]

    def test_workflow(self):
        self.cli("check")
        block = self.cli("open", SQL)
        self.assertEqual(self.focus(), self.anchor)
        status = json.loads(self.cli("status"))
        self.assertEqual(status["block"], block)
        self.assertEqual(status["flavor"], "xyz.rishit.sql" if self.native else "com.superlogical.terminal.shell")
        # The native block waits for a client to size its terminal before drawing.
        self.rex("block", "call", "-b", block, "resize", '{"columns":60,"rows":12}')
        screen = lambda: self.rex("capture", "-b", block, "--trim")
        self.wait(lambda: "FROM orders" in screen())
        self.assertIn("y Copy", screen())
        self.assertEqual(self.copies(), [])
        self.rex("send", "-b", block, "y")
        self.wait(lambda: bool(self.copies()))
        self.assertEqual(self.copies(), [SQL])
        self.assertIn("Copied", screen())
        updated = "SELECT 'second';\r\n" + "\n".join(f"-- line {i}" for i in range(80))
        self.assertEqual(self.cli("open", updated), block)
        self.wait(lambda: "second" in screen())
        self.assertNotIn("orders", screen())
        self.rex("send", "-b", block, "G")
        self.wait(lambda: "line 79" in screen())
        self.rex("do", "-b", self.anchor, "copy_sql")
        self.wait(lambda: len(self.copies()) == 2)
        self.assertEqual(self.copies()[-1], updated)
        self.rex("send", "-b", block, "q")
        self.wait(lambda: block not in self.rex("block", "ls", "--json", "-s", self.session))
        self.cli("status", fail=True)
        self.assertNotEqual(self.cli("open", SQL), block)
        self.cli("close")
        self.cli("status", fail=True)

    def test_guard(self):
        for anchor in ("", "shell", "block:00000000-0000-0000-0000-000000000000"):
            self.cli("check", anchor=anchor, fail=True)
            self.cli("open", SQL, anchor=anchor, fail=True)
        for bad in ("   ", "\x1b]52;c;aa\a", "x" * 262145):
            self.cli("open", bad, fail=True)
        self.assertEqual(len(json.loads(self.rex("block", "ls", "-s", self.session, "--json"))["blocks"]), 1)

    def test_ten_queries(self):
        queries = [f"SELECT {i} AS value;" for i in range(1, 11)]
        queries[2] = "-- Keep me\nSELECT\t'café; 東京', $$x;y$$;\n\nSELECT 3;"
        batch = "\n\n".join(f"-- {i}. Report {i}\n{sql}" for i, sql in enumerate(queries, 1))
        block = self.cli("open --batch", batch + "\n")
        self.assertEqual(self.focus(), self.anchor)
        self.assertEqual(len(json.loads(self.rex("block", "ls", "-s", self.session, "--json"))["blocks"]), 2)
        self.rex("block", "call", "-b", block, "resize", '{"columns":54,"rows":12}')
        screen = lambda: self.rex("capture", "-b", block, "--trim")
        keys = lambda *names: self.rex("send-key", "-b", block, *names)
        self.wait(lambda: "1/10" in screen())
        self.assertIn("Report 1", screen())
        self.assertNotIn("Report 2", screen())
        self.assertIn("Y Copy all", screen())
        keys("left")
        self.wait(lambda: "10/10" in screen())
        keys("right", "right", "right")
        self.wait(lambda: "3/10" in screen())
        self.assertIn("Report 3", screen())
        self.assertEqual(self.copies(), [])
        keys("y")
        self.wait(lambda: len(self.copies()) == 1)
        self.assertEqual(self.copies(), [queries[2]])
        keys("shift+y")
        self.wait(lambda: len(self.copies()) == 2)
        self.assertEqual(self.copies()[-1], batch)
        self.assertIn("Copied all", screen())
        self.rex("do", "-b", self.anchor, "copy_sql")
        self.wait(lambda: len(self.copies()) == 3)
        self.assertEqual(self.copies()[-1], queries[2])
        keys("left")
        self.wait(lambda: "2/10" in screen())
        self.cli("copy --all")
        self.wait(lambda: len(self.copies()) == 4)
        self.assertEqual(self.copies()[-1], batch)
        self.assertEqual(self.cli("open", SQL), block)
        self.wait(lambda: "FROM orders" in screen())
        self.assertNotIn("Copy all", screen())
        self.assertNotIn("/10", screen())
        self.cli("copy")
        self.wait(lambda: len(self.copies()) == 5)
        self.assertEqual(self.copies()[-1], SQL)

    def test_batch_validation(self):
        original = "-- 1. Label\nSELECT 1;\n\n-- 2. More\nSELECT 2;\n"
        block = self.cli("open", original)
        self.rex("block", "call", "-b", block, "resize", '{"columns":50,"rows":10}')
        for bad in ("SELECT 1;", "-- 1. Alone\nSELECT 2;", "-- 1. A\n\n-- 2. B\nSELECT 2;",
                    "-- 1. A\nSELECT 1;\n-- 3. C\nSELECT 3;", "lost\n" + original,
                    original + "-- 3. Empty\n", original + "-- 3.\nSELECT 3;"):
            self.cli("open --batch", bad, fail=True)
        self.assertEqual(json.loads(self.cli("status"))["block"], block)
        self.cli("copy")
        self.wait(lambda: bool(self.copies()))
        self.assertEqual(self.copies(), [original])

    def test_batch_scroll_resize_and_replace(self):
        long_query = "\r\n".join(f"SELECT {i};" for i in range(20))
        batch = f"-- 1. Long report on sales and products\r\n{long_query}\r\n-- 2. 東京\r\nSELECT '東京';"
        block = self.cli("open --batch", batch)
        screen = lambda: self.rex("capture", "-b", block, "--trim")
        self.rex("block", "call", "-b", block, "resize", '{"columns":24,"rows":7}')
        self.wait(lambda: "1/2" in screen())
        self.assertIn("Y Copy all", screen())
        self.rex("send", "-b", block, "G")
        self.wait(lambda: "SELECT 19" in screen())
        self.rex("send-key", "-b", block, "right")
        self.wait(lambda: "2/2" in screen())
        self.rex("block", "call", "-b", block, "resize", '{"columns":60,"rows":10}')
        self.wait(lambda: "SELECT '東京';" in screen())
        self.assertIn("2/2", screen())
        self.rex("send-key", "-b", block, "left")
        self.wait(lambda: "SELECT 0" in screen())
        self.cli("copy")
        self.wait(lambda: len(self.copies()) == 1)
        self.assertEqual(self.copies()[0], long_query)
        self.rex("send-key", "-b", block, "right")
        self.wait(lambda: "2/2" in screen())
        replacement = "-- 1. Fresh\nSELECT 42;\n\n-- 2. Next\nSELECT 43;"
        self.assertEqual(self.cli("open --batch", replacement), block)
        self.wait(lambda: "Fresh" in screen())
        self.assertIn("1/2", screen())
        self.assertNotIn("東京", screen())
        self.cli("copy --all")
        self.wait(lambda: len(self.copies()) == 2)
        self.assertEqual(self.copies()[-1], replacement)

    def test_format_toggle_and_copy(self):
        original = "SELECT\tid, name FROM users WHERE active;\r\n"
        block = self.cli("open", original)
        self.rex("block", "call", "-b", block, "resize", '{"columns":54,"rows":12}')
        screen = lambda: self.rex("capture", "-b", block, "--trim")
        self.wait(lambda: "f Format" in screen())
        self.assertNotIn("Pick", screen())
        self.rex("send-key", "-b", block, "f")
        self.wait(lambda: "f Original" in screen())
        self.assertIn("SELECT\n    id,\n    name\n  FROM users", screen())
        self.assertEqual(self.copies(), [])
        self.rex("do", "-b", self.anchor, "copy_sql")
        self.wait(lambda: len(self.copies()) == 1)
        self.assertEqual(self.copies()[0], "SELECT\n  id,\n  name\nFROM users\nWHERE active;")
        self.rex("send-key", "-b", block, "f", "y")
        self.wait(lambda: len(self.copies()) == 2)
        self.assertEqual(self.copies()[-1], original)

    def test_picker(self):
        # No Rex.app is attached. Exercise the actual action, substituting only
        # the human's response to the native picker. Cancel the second time.
        config = self.home / "init.lua"
        with config.open("a") as file:
            file.write('''
rex.ui.pick = function(prompt)
  assert(#prompt.items == 3)
  assert(prompt.items[2].title == "2. Paid orders")
  assert(prompt.items[3].title == "3. Paid orders")
  if prompt.items[2].detail == "Current" then return nil, "cancelled" end
  return prompt.items[2].id
end
''')
        self.rex("config", "reload")
        batch = ("-- 1. Users\nSELECT id FROM users;\n\n-- 2. Paid orders\nSELECT amount FROM orders;"
                 "\n\n-- 3. Paid orders\nSELECT date FROM orders;")
        block = self.cli("open --batch", batch)
        self.rex("block", "call", "-b", block, "resize", '{"columns":34,"rows":10}')
        screen = lambda: self.rex("capture", "-b", block, "--trim")
        self.wait(lambda: "⌘⇧L Pick" in screen())
        self.rex("send-key", "-b", block, "f")
        self.wait(lambda: "f Original" in screen())
        self.rex("do", "-b", self.anchor, "pick_sql")
        self.wait(lambda: "2/3" in screen())
        self.assertIn("amount", screen())
        self.assertIn("f Original", screen())
        self.assertEqual(self.focus(), self.anchor)
        self.rex("do", "-b", block, "pick_sql")
        self.assertIn("2/3", screen())
        self.assertEqual(self.copies(), [])
        items = json.loads(self.cli("list", anchor=block))
        self.assertTrue(items[1]["current"])
        self.assertNotIn("SELECT", str(items))
        self.cli("copy --all")
        self.wait(lambda: len(self.copies()) == 1)
        self.assertEqual(self.copies()[-1], batch.replace("SELECT ", "SELECT\n  ").replace(" FROM", "\nFROM"))
        self.cli("select " + items[2]["id"], anchor=block)
        self.wait(lambda: "3/3" in screen())
        self.cli("open --batch", batch)
        self.cli("select " + items[1]["id"], fail=True)
        self.wait(lambda: "1/3" in screen())
        self.assertIn("f Format", screen())

    def test_two_agents(self):
        other = json.loads(self.rex("split", "-s", self.session, "--shell=none", "--json",
                                    "--", "/bin/cat"))["block_ids"][0]
        first = self.cli("open", SQL)
        second = self.cli("open", "SELECT 2;", anchor=other)
        self.assertNotEqual(first, second)
        self.assertEqual(self.cli("open", "SELECT 3;"), first)
        self.cli("close")
        self.assertEqual(json.loads(self.cli("status", anchor=other))["block"], second)

    def test_parallel_open_and_wrapping(self):
        sql = "SELECT\t'" + "東京 café " * 20 + "' AS title;\n"
        with ThreadPoolExecutor(max_workers=2) as workers:
            first, second = workers.map(lambda _: self.cli("open", sql), range(2))
        self.assertEqual(first, second)
        self.rex("block", "call", "-b", first, "resize", '{"columns":30,"rows":8}')
        self.wait(lambda: "j/k" in self.rex("capture", "-b", first, "--trim"))
        self.cli("copy")
        self.wait(lambda: bool(self.copies()))
        self.assertEqual(self.copies(), [sql])
        for entry in (self.home / "Library/Caches/rex-sql").iterdir():
            if entry.is_file():
                self.assertNotIn(b"SELECT", entry.read_bytes())


if __name__ == "__main__":
    unittest.main()
