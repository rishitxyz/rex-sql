"""Terminal viewer for Rex 1.0 on macOS. Rex 1.1 uses plugin/init.lua."""
import base64
import json
import os
from pathlib import Path
import re
import select
import signal
import socket
import sys
import termios
import time
import tty
import unicodedata

RESET = "\033[0m"
ACCENT = "\033[1;36m"
DIM = "\033[2m"
TOKEN = re.compile(
    r'''(--.*)|('[^']*'|\b\d+\b)|\b(SELECT|FROM|WHERE|JOIN|ON|GROUP|BY|ORDER|AS|'''
    r'''WITH|AND|OR|IN|BETWEEN|DISTINCT|LIMIT|OFFSET|DESC|ASC|INSERT|INTO|VALUES|'''
    r'''UPDATE|SET|DELETE|HAVING|LEFT|RIGHT|INNER|OUTER|WHEN|THEN|CASE|END|NULL)\b''',
    re.I,
)


def highlight(match):
    return (DIM, "\033[32m", ACCENT)[match.lastindex - 1] + match[0] + RESET


def wrap(sql, width):
    for line in sql.replace("\r\n", "\n").removesuffix("\n").replace("\t", "    ").split("\n"):
        start = used = 0
        for i, char in enumerate(line):
            cells = 0 if unicodedata.combining(char) else 1 + (unicodedata.east_asian_width(char) in "WF")
            if used + cells > width:
                yield line[start:i]
                start, used = i, 0
            used += cells
        yield line[start:]


def write(data):
    sys.stdout.write(data)
    sys.stdout.flush()


class Viewer:
    def __init__(self):
        self.queries = []
        self.formatted = False
        self.select(0)

    def select(self, index):
        self.index = index
        self.offset = self.copied_until = 0
        self.layout_width = None

    def text(self, query):
        return query.get("formatted", query["sql"]) if self.formatted else query["sql"]

    def draw(self):
        width, height = os.get_terminal_size()
        pad = "  " if width >= 30 else ""
        room = max(2, width - 2 * len(pad))
        multiple = len(self.queries) > 1
        query = self.queries[self.index] if self.queries else {"sql": "Waiting for SQL…"}
        if self.layout_width != width:
            self.rows = list(wrap(self.text(query), room))
            self.layout_width = width
        out = ["\033[H\033[2J"]
        top = 2 if height >= 6 else 1
        if multiple and height >= 3:
            counter = f"{self.index + 1}/{len(self.queries)}"
            if room >= len(counter) + 4:
                counter = f"← {counter} →"
            column = max(1, width - len(pad) - len(counter) + 1)
            available = room - len(counter) - 2
            title = query["title"] if available >= 2 else ""
            if title and next(wrap(title, available)) != title:
                title = next(wrap(title, available - 1)) + "…"
            out.append(f"{pad}{ACCENT}{title}{RESET}\033[1;{column}H{counter}")
            top = 3 if height >= 6 else 2
        two_rows = multiple and room < 40 and height >= 6
        page = max(1, height - top - 1 - two_rows)
        self.last = max(0, len(self.rows) - page)
        self.offset = max(0, min(self.offset, self.last))
        for i, line in enumerate(self.rows[self.offset:self.offset + page], top):
            out.append(f"\033[{i};1H{pad}" + TOKEN.sub(highlight, line))
        hint = self.feedback if self.copied_until > time.monotonic() else "y Copy"
        keys = "  Y Copy all" if multiple and hint != "Copied all" else ""
        controls = "f Original" if self.formatted else "f Format"
        if multiple:
            controls += "  ⌘⇧L Pick"
        if two_rows:
            out.append(f"\033[{height - 1};1H{pad}{DIM}{controls}{RESET}")
        else:
            keys += "  " + controls
        if self.last:
            free = room - len(hint + keys)
            if free >= 6:
                keys += "   j/k Scroll" if free >= 13 else "   j/k"
                pos = f"   {self.offset + page}/{len(self.rows)}"
                if len(hint + keys + pos) <= room:
                    keys += pos
        if len(hint + keys) + 9 <= room:
            keys += "  q Close"
        out.append(f"\033[{height};1H{pad}{ACCENT}{hint}{DIM}{keys}{RESET}")
        write("".join(out))

    def copy(self, copy_all=False):
        if not self.queries:
            return
        if copy_all and len(self.queries) > 1:
            sql = "\n\n".join(f"-- {i}. {q['title']}\n{self.text(q)}"
                              for i, q in enumerate(self.queries, 1))
            self.feedback = "Copied all"
        else:
            sql = self.text(self.queries[self.index])
            self.feedback = "Copied"
        # Rex delivers OSC 52 to the connected client, as for native blocks.
        write("\033]52;c;" + base64.b64encode(sql.encode()).decode() + "\a")
        self.copied_until = time.monotonic() + 1.5

    def request(self, conn):
        conn.settimeout(3)
        with conn.makefile("rb") as stream:
            data = json.loads(stream.read(2 * 1024 * 1024))
        if data["command"] == "open":
            self.queries = data.get("queries") or [{"sql": data["sql"]}]
            self.formatted = False
            self.select(0)
        elif data["command"] == "list" and self.queries:
            items = [{"id": q["id"], "title": q.get("title", "SQL query"), "current": i == self.index}
                     for i, q in enumerate(self.queries)]
            conn.sendall(b"+" + json.dumps({"items": items}).encode())
            return
        elif data["command"] == "select":
            for i, query in enumerate(self.queries):
                if query["id"] == data["id"]:
                    self.select(i)
                    break
            else:
                return
        elif data["command"] in ("copy", "copy_all") and self.queries:
            self.copy(data["command"] == "copy_all")
        else:
            return
        self.draw()
        conn.sendall(b"+")

    def key(self, key):
        if key in (b"y", b"Y"):
            self.copy(key == b"Y")
        elif key == b"f":
            self.formatted = not self.formatted
            self.select(self.index)
        elif key in (b"\033[C", b"\033[D") and len(self.queries) > 1:
            delta = 1 if key == b"\033[C" else -1
            self.select((self.index + delta) % len(self.queries))
        elif key in (b"j", b"\033[B"):
            self.offset += 1
        elif key in (b"k", b"\033[A"):
            self.offset -= 1
        elif key in (b"g", b"G"):
            self.offset = self.last if key == b"G" else 0

    def run(self, listener):
        # Wake select on resize without writing to stdout from a signal handler.
        read_fd, write_fd = os.pipe()
        os.set_blocking(write_fd, False)
        signal.set_wakeup_fd(write_fd)
        signal.signal(signal.SIGWINCH, lambda *_: None)
        signal.signal(signal.SIGHUP, lambda *_: sys.exit(0))
        signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
        self.draw()
        pending = b""
        while True:
            timeout = max(0, self.copied_until - time.monotonic()) if self.copied_until else None
            ready, _, _ = select.select([listener, sys.stdin, read_fd], [], [], timeout)
            if read_fd in ready:
                os.read(read_fd, 1024)
            if not ready:
                self.copied_until = 0
            if listener in ready:
                with listener.accept()[0] as conn:
                    try:
                        self.request(conn)
                    except (ValueError, OSError, KeyError):
                        pass
                continue
            if sys.stdin in ready:
                chunk = os.read(0, 64)
                if not chunk:
                    return
                # One read may contain several arrow keys or just part of one.
                pending += chunk
                while pending:
                    if pending in (b"\033", b"\033["):
                        break
                    size = 3 if pending.startswith(b"\033[") else 1
                    key, pending = pending[:size], pending[size:]
                    if key in (b"q", b"\x03"):
                        return
                    self.key(key)
            self.draw()


if __name__ == "__main__":
    path = Path(os.environ["REX_BLOCK"][6:] + ".sock")
    original = termios.tcgetattr(0)
    with socket.socket(socket.AF_UNIX) as server:
        server.bind(str(path))
        server.listen()
        try:
            tty.setraw(0)
            write("\033[?1049h\033[?25l\033[?7l")
            Viewer().run(server)
        finally:
            path.unlink(missing_ok=True)
            write(RESET + "\033[?7h\033[?25h\033[?1049l")
            termios.tcsetattr(0, termios.TCSANOW, original)
