#!/usr/bin/env python3
"""Compares running programs: start, first picture, memory, idle work and answers to keys.

    python3 bench/run.py rust=./nodash-1.0.5 blood=./nodash-linux-v2.0.0 [--part NAME]

Takes about a minute. The programs take turns, each in its own pseudo-terminal of 80x24 with a
temporary home folder. The first run of each kind only warms the caches and is not counted.
Results are the middle value and, in brackets, the range of the middle half of the runs.
"""

import argparse
import fcntl
import json
import os
import pty
import select
import shutil
import signal
import statistics
import struct
import tempfile
import termios
import time

CORNER = "┘".encode()  # drawn last in both boxes, the list and the key help
# What 1.0.5 sends five times a second while nothing changes; that is no answer to a key.
NOTHING_NEW = b"\x1b[39m\x1b[49m\x1b[59m\x1b[0m\x1b[?25l"


def show(values, unit, digits=2):
    values = sorted(values)
    low, _, high = statistics.quantiles(values, n=4)
    return f"{statistics.median(values):,.{digits}f} {unit} [{low:,.{digits}f} to {high:,.{digits}f}], n={len(values)}"


def make_home(folder, count):
    home = os.path.join(folder, f"home-{count}")
    os.mkdir(home)
    projects = [
        {
            "name": f"project-{i:05}",
            "path": f"/home/someone/code/group-{i % 37}/project-{i:05}",
            "last_opened": f"2025-{i % 12 + 1:02}-{i % 28 + 1:02}T{i % 24:02}:{i % 60:02}:07.{i:09}Z" if i % 4 else None,
            "node_version": f"{16 + i % 8}.{i % 20}.0" if i % 3 else None,
        }
        for i in range(count)
    ]
    with open(os.path.join(home, ".nodash_projects.json"), "w") as f:
        json.dump(projects, f, indent=2)
    return home


class App:
    """The dashboard in a pseudo-terminal."""

    def __init__(self, program, home):
        env = {"HOME": home, "TERM": "xterm-256color", "COLORTERM": "truecolor", "LANG": "C.UTF-8", "PATH": "/usr/bin:/bin", "SHELL": "/bin/bash"}
        main, side = pty.openpty()
        fcntl.ioctl(side, termios.TIOCSWINSZ, struct.pack("HHHH", 24, 80, 0, 0))
        self.fd = main
        self.start = time.perf_counter_ns()
        self.pid = os.posix_spawn(
            program, [program], env, setsid=True,
            file_actions=[(os.POSIX_SPAWN_OPEN, 0, os.ttyname(side), os.O_RDWR, 0), (os.POSIX_SPAWN_DUP2, 0, 1), (os.POSIX_SPAWN_DUP2, 0, 2)],
        )
        seen = b""
        while seen.count(CORNER) < 2:
            if not select.select([main], [], [], 10)[0]:
                raise SystemExit(f"{program} drew no picture")
            piece = os.read(main, 1 << 16)
            if b"\x1b[6n" in piece:  # "where is the cursor?", which every terminal answers
                os.write(main, b"\x1b[1;1R")
            seen += piece
        self.first_picture = (time.perf_counter_ns() - self.start) / 1e6
        os.close(side)

    def drain(self, quiet):
        """Reads until nothing of substance came for `quiet` seconds; the time of the last piece."""
        last = None
        end = time.perf_counter() + quiet
        while (left := end - time.perf_counter()) > 0:
            if select.select([self.fd], [], [], left)[0]:
                piece = os.read(self.fd, 1 << 16)
                if piece != NOTHING_NEW:
                    last = time.perf_counter_ns()
                    end = time.perf_counter() + quiet
        return last

    def key(self, key):
        sent = time.perf_counter_ns()
        os.write(self.fd, key)
        last = self.drain(0.03)
        return (last - sent) / 1e6 if last else None

    def cpu(self):
        """Processor time used so far in milliseconds, and how often the program woke up."""
        total = wakes = 0
        for thread in os.listdir(f"/proc/{self.pid}/task"):
            with open(f"/proc/{self.pid}/task/{thread}/schedstat") as f:
                total += int(f.read().split()[0])
            with open(f"/proc/{self.pid}/task/{thread}/status") as f:
                wakes += sum(int(line.split()[1]) for line in f if line.startswith("voluntary"))
        return total / 1e6, wakes

    def memory(self):
        """Peak RSS, RSS and PSS in KiB."""
        out = {}
        for file in ("status", "smaps_rollup"):
            with open(f"/proc/{self.pid}/{file}") as f:
                for line in f:
                    name, _, rest = line.partition(":")
                    if rest.strip().endswith("kB"):
                        out[name] = int(rest.split()[0])
        return out["VmHWM"], out["Rss"], out["Pss"]

    def close(self):
        os.kill(self.pid, signal.SIGKILL)
        os.waitpid(self.pid, 0)
        os.close(self.fd)


def size(programs, homes):
    for name, program in programs:
        copy = tempfile.mktemp(prefix="nodash-strip-")
        shutil.copy(program, copy)
        os.spawnlp(os.P_WAIT, "strip", "strip", copy)
        print(f"  {name}: {os.path.getsize(program):,} bytes, stripped {os.path.getsize(copy):,} bytes")
        os.unlink(copy)


def version(programs, homes):
    times = {name: [] for name, _ in programs}
    quiet = [(os.POSIX_SPAWN_OPEN, 1, "/dev/null", os.O_WRONLY, 0)]
    for round_ in range(1001):
        for name, program in programs:
            start = time.perf_counter_ns()
            pid = os.posix_spawn(program, [program, "version"], {"HOME": homes[4]}, file_actions=quiet)
            os.waitpid(pid, 0)
            if round_:
                times[name].append((time.perf_counter_ns() - start) / 1e6)
    for name, values in times.items():
        print(f"  {name}: {show(values, 'ms')}")


def picture(programs, homes):
    for count, home in homes.items():
        times = {name: [] for name, _ in programs}
        for round_ in range(101 if count < 10000 else 61):
            for name, program in programs:
                app = App(program, home)
                if round_:
                    times[name].append(app.first_picture)
                app.close()
        for name, values in times.items():
            print(f"  {count:,} projects, {name}: {show(values, 'ms')}")


def memory(programs, homes):
    for count, home in homes.items():
        found = {name: [] for name, _ in programs}
        for _ in range(7):
            for name, program in programs:
                app = App(program, home)
                app.drain(0.25)
                found[name].append(app.memory())
                app.close()
        for name, values in found.items():
            for what, column in zip(("peak RSS", "idle RSS", "idle PSS"), zip(*values)):
                print(f"  {count:,} projects, {name}, {what}: {show([v / 1024 for v in column], 'MiB')}")


def idle(programs, homes):
    seconds = 5
    for count in (4, 10000):
        found = {name: [] for name, _ in programs}
        for _ in range(2):
            apps = [(name, App(program, homes[count])) for name, program in programs]
            for _, app in apps:
                app.drain(0.3)
            before = [app.cpu() for _, app in apps]
            time.sleep(seconds)
            for (name, app), (cpu, wakes) in zip(apps, before):
                now = app.cpu()
                found[name].append(((now[0] - cpu) / seconds, (now[1] - wakes) / seconds))
                app.close()
        for name, values in found.items():
            cpu, wakes = (statistics.mean(v) for v in zip(*values))
            print(f"  {count:,} projects, {name}: {cpu:.2f} ms of processor time per second, {wakes:.1f} wake-ups per second")


def keys(programs, homes):
    kinds = {"search": [b"/", *([b"9", b"7", b"\x7f", b"\x7f", b"p", b"r", b"\x7f", b"\x7f"] * 3)], "move": [b"\x1b[B", b"\x1b[A"] * 10}
    for count in (4, 10000):
        for kind, sequence in kinds.items():
            if count == 4 and kind == "search":
                sequence = [b"/", *[b"1", b"\x7f"] * 8]
            times = {name: [] for name, _ in programs}
            for _ in range(3):
                for name, program in programs:
                    app = App(program, homes[count])
                    app.drain(0.2)
                    for i, key in enumerate(sequence):
                        took = app.key(key)
                        if i and took is not None:
                            times[name].append(took)
                    app.close()
            for name, values in times.items():
                if len(values) > 2:
                    print(f"  {count:,} projects, {kind}, {name}: {show(values, 'ms')}")


PARTS = {
    "size": size, "start of `version`": version, "start to first full picture": picture, "memory": memory,
    "idle": idle, "key to finished picture": keys,
}


def main():
    options = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    options.add_argument("program", nargs="+", metavar="NAME=PROGRAM")
    options.add_argument("--part", choices=PARTS, action="append")
    options = options.parse_args()
    programs = [(name, os.path.abspath(path)) for name, path in (p.split("=", 1) for p in options.program)]
    with tempfile.TemporaryDirectory(prefix="nodash-bench-") as folder:
        homes = {count: make_home(folder, count) for count in (4, 1000, 10000)}
        for name, part in PARTS.items():
            if not options.part or name in options.part:
                print(f"{name}:", flush=True)
                part(programs, homes)


if __name__ == "__main__":
    main()
