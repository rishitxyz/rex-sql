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
    sql = ""
    offset = 0
    copied_until = 0
    layout_width = None

    def draw(self):
        width, height = os.get_terminal_size()
        pad = "  " if width >= 30 else ""
        if self.layout_width != width:
            self.rows = list(wrap(self.sql or "Waiting for SQL…", max(2, width - len(pad) * 2)))
            self.layout_width = width
        top = 2 if height >= 6 else 1
        page = max(1, height - top - 1)
        self.last = max(0, len(self.rows) - page)
        self.offset = max(0, min(self.offset, self.last))
        out = ["\033[H\033[2J"]
        for i, line in enumerate(self.rows[self.offset:self.offset + page], top):
            out.append(f"\033[{i};1H{pad}" + TOKEN.sub(highlight, line))
        hint = "Copied" if self.copied_until > time.monotonic() else "y Copy"
        room = width - 2 * len(pad)
        keys = "   q Close" if room >= 16 else ""
        if self.last and room >= 22:
            keys += "   j/k Scroll" if room >= 29 else "   j/k"
            pos = f"   {self.offset + page}/{len(self.rows)}"
            if len(hint + keys + pos) <= room:
                keys += pos
        out.append(f"\033[{height};1H{pad}{ACCENT}{hint}{DIM}{keys}{RESET}")
        write("".join(out))

    def copy(self):
        if self.sql:
            # Rex delivers OSC 52 to the connected client, as for native blocks.
            write("\033]52;c;" + base64.b64encode(self.sql.encode()).decode() + "\a")
            self.copied_until = time.monotonic() + 1.5

    def request(self, conn):
        conn.settimeout(3)
        with conn.makefile("rb") as stream:
            data = json.loads(stream.read(2 * 1024 * 1024))
        if data["command"] == "open":
            self.sql = data["sql"]
            self.offset = self.copied_until = 0
            self.layout_width = None
        elif data["command"] == "copy" and self.sql:
            self.copy()
        else:
            return
        self.draw()
        conn.sendall(b"+")

    def run(self, listener):
        # Wake select on resize without writing to stdout from a signal handler.
        read_fd, write_fd = os.pipe()
        os.set_blocking(write_fd, False)
        signal.set_wakeup_fd(write_fd)
        signal.signal(signal.SIGWINCH, lambda *_: None)
        signal.signal(signal.SIGHUP, lambda *_: sys.exit(0))
        signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
        self.draw()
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
                key = os.read(0, 64)
                if key in (b"q", b"\x03", b""):
                    return
                if key == b"y":
                    self.copy()
                elif key in (b"j", b"\033[B"):
                    self.offset += 1
                elif key in (b"k", b"\033[A"):
                    self.offset -= 1
                elif key in (b"g", b"G"):
                    self.offset = self.last if key == b"G" else 0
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
