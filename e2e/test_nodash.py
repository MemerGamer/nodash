#!/usr/bin/env python3
"""End-to-end tests: the real program in a real terminal (tmux), with real shells.

    NODASH=./nodash-linux-v2.0.0 python3 e2e/test_nodash.py -v

NODASH      the program to test
NODASH_OLD  nodash 1.0.5, to compare the screens and the project list (those tests are skipped
            without it)
ZSH, FISH   other places for these shells; a shell that is not installed is skipped

Every test has its own home folder. Terminals, curl, pacman and sudo are fakes that only write down
how they were called, so no window opens and nothing is downloaded or installed.
"""

import hashlib
import json
import os
import re
import shutil
import signal
import stat
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

NODASH = Path(os.environ["NODASH"]).resolve()
OLD = Path(os.environ["NODASH_OLD"]).resolve() if os.environ.get("NODASH_OLD") else None
TERMINALS = ["kitty", "alacritty", "wezterm", "ghostty", "xterm", "gnome-terminal", "konsole"]
NASTY = "it's a $HOME; touch pwned `touch pwned` \"x\" \\' é日本"

# A stand-in for nvm: `nvm use` fails until `nvm install` ran, as with a missing Node.js version.
FAKE_NVM = """
nvm() {
  case "$1" in
    use) [ -n "$FAKE_INSTALLED" ] && export FAKE_NODE=used ;;
    install) export FAKE_NODE="installed $(cat .nvmrc)" ;;
  esac
}
"""
FAKE_NVM_FISH = """
function nvm
  if test "$argv[1]" = install
    set -gx FAKE_NODE "installed "(cat .nvmrc)
  else
    return 1
  end
end
"""


class Server:
    """The tmux server of the running test; each test gets its own, away from the user's."""

    count = 0
    socket = ""

    @classmethod
    def new(cls):
        cls.count += 1
        cls.socket = f"nodash-test-{os.getpid()}-{cls.count}"


def tmux(*args, check=True):
    done = subprocess.run(["tmux", "-L", Server.socket, "-f", "/dev/null", *args], capture_output=True, text=True)
    if check and done.returncode != 0:
        raise RuntimeError(f"tmux {args}: {done.stderr}")
    return done.stdout


def wait_until(check, what, seconds=5):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        value = check()
        if value:
            return value
        time.sleep(0.02)
    raise AssertionError(f"timed out: {what}")


class Pane:
    """One command in its own tmux window, with exactly the environment `env`."""

    count = 0

    def __init__(self, argv, env, cwd, cols=80, rows=24):
        Pane.count += 1
        self.name = f"pane{Pane.count}"
        full = {"TERM": "tmux-256color", "LANG": "C.UTF-8", **env}
        command = ["env", "-i", *[f"{k}={v}" for k, v in full.items()], *map(str, argv)]
        tmux("new-session", "-d", "-s", self.name, "-x", str(cols), "-y", str(rows), "-c", str(cwd),
             ";", "set-option", "-g", "remain-on-exit", "on", ";", "respawn-pane", "-k", "-c", str(cwd), "--", *command)

    def text(self, colors=False):
        return tmux("capture-pane", "-p", *(["-e"] if colors else []), "-t", self.name)

    def wait(self, needle, seconds=5):
        try:
            wait_until(lambda: needle in self.text(), needle, seconds)
        except AssertionError:
            raise AssertionError(f"{needle!r} did not appear:\n{self.text()}") from None
        return self.text()

    def settled(self):
        """The screen once it has stopped changing."""
        last, since = self.text(), time.monotonic()
        while time.monotonic() - since < 0.35:
            time.sleep(0.05)
            now = self.text()
            if now != last:
                last, since = now, time.monotonic()
        return last

    def keys(self, *keys):
        for key in keys:
            tmux("send-keys", "-t", self.name, key)
            if key == "Escape":
                time.sleep(0.2)  # right before another key, Escape means Alt

    def write(self, text):
        tmux("send-keys", "-t", self.name, "-l", text)

    def resize(self, cols, rows):
        tmux("resize-window", "-t", self.name, "-x", str(cols), "-y", str(rows))

    def pid(self):
        return int(tmux("display-message", "-p", "-t", self.name, "#{pane_pid}"))

    def exit_status(self):
        """Waits for the end of the command."""
        def dead():
            out = tmux("display-message", "-p", "-t", self.name, "#{pane_dead}:#{pane_dead_status}:#{pane_dead_signal}").strip().split(":")
            return out if out[0] == "1" and (out[1] or out[2]) else None  # the status can come later
        out = wait_until(dead, "the end of the program")
        return int(out[1]) if out[1] else -int(out[2])


def project(name, path="/nowhere", opened=None, version=None):
    return {"name": name, "path": str(path), "last_opened": opened, "node_version": version}


class Case(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="nodash-e2e-")).resolve()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.home = self.dir / "home"
        self.bin = self.dir / "bin"
        self.tmp = self.dir / "tmp"
        for folder in (self.home, self.bin, self.tmp):
            folder.mkdir()
        self.list = self.home / ".nodash_projects.json"
        self.env = {"HOME": str(self.home), "PATH": f"{self.bin}:/usr/bin:/bin", "TMPDIR": str(self.tmp), "SHELL": "/bin/bash", "TZ": "UTC"}
        Server.new()
        self.addCleanup(lambda: tmux("kill-server", check=False))

    def save(self, projects):
        self.list.write_text(json.dumps(projects, indent=2, ensure_ascii=False))

    def saved(self):
        return json.loads(self.list.read_text())

    def run_nodash(self, *args, program=NODASH, cwd=None, **env):
        return subprocess.run([program, *args], env={**self.env, **env}, cwd=cwd or self.dir, capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=60)

    def open_nodash(self, program=NODASH, cols=80, rows=24, **env):
        pane = Pane([program], {**self.env, **env}, self.dir, cols, rows)
        pane.wait("rojects" if cols > 14 else "─")
        return pane

    def script(self, name, body):
        file = self.bin / name
        file.write_text(f"#!/bin/bash\n{body}\n")
        file.chmod(0o755)
        return file

    def fake_terminal(self, name):
        """Writes its arguments and environment to files, ended by NUL, like /proc does."""
        out = self.dir / f"called-{name}"
        self.script(name, f'printf "%s\\0" "$@" > {out}.tmp; env -0 > {out}.env; mv {out}.tmp {out}')
        return out


class Commands(Case):
    def test_version_and_help(self):
        for word in ("version", "--version", "-v"):
            self.assertEqual(self.run_nodash(word).stdout, "nodash version: v2.0.0\n")
        for word in ("help", "--help", "-h"):
            self.assertIn("INTERACTIVE CONTROLS:", self.run_nodash(word).stdout)

    def test_unknown_command(self):
        done = self.run_nodash("what\x1b[31m")
        self.assertEqual(done.stdout.splitlines()[1], "Use 'nodash help' for available commands")
        self.assertTrue(done.stdout.startswith("Unknown command: what"))
        self.assertNotIn("\x1b", done.stdout)

    def test_without_a_terminal(self):
        done = self.run_nodash()
        self.assertEqual((done.returncode, done.stdout), (1, ""))
        self.assertIn("needs a terminal", done.stderr)

    def test_add(self):
        folder = self.dir / NASTY
        folder.mkdir()
        (folder / ".nvmrc").write_text("v20.3.0\n")
        first = self.run_nodash("add", cwd=folder)
        self.assertIn(f"Added '{NASTY}' to nodash", first.stdout)
        self.assertIn("Node version: 20.3.0", first.stdout)
        self.assertEqual(self.saved(), [project(NASTY, folder, None, "20.3.0")])
        self.assertIn("already exists", self.run_nodash("add", cwd=folder).stdout)
        self.assertEqual(len(self.saved()), 1)

    def test_adding_at_the_same_time_loses_nothing(self):
        folders = [self.dir / f"app-{i}" for i in range(24)]
        for folder in folders:
            folder.mkdir()
        running = [subprocess.Popen([NODASH, "add"], cwd=f, env=self.env, stdout=subprocess.DEVNULL) for f in folders]
        self.assertEqual([p.wait() for p in running], [0] * len(folders))
        self.assertEqual({p["path"] for p in self.saved()}, {str(f) for f in folders})

    def test_a_broken_list_is_reported_and_kept(self):
        for broken in ('[{"name": "a"', "", '{"a": 1}'):
            self.list.write_text(broken)
            for args in ([], ["add"]):
                done = self.run_nodash(*args)
                self.assertEqual(done.returncode, 1)
                self.assertIn("The file was not changed", done.stderr)
                self.assertEqual(self.list.read_text(), broken)

    @unittest.skipIf(os.geteuid() == 0, "root may write everywhere")
    def test_a_list_that_cannot_be_saved_is_reported_and_kept(self):
        self.save([project("one")])
        before = self.list.read_bytes()
        self.home.chmod(0o555)
        self.addCleanup(self.home.chmod, 0o755)
        done = self.run_nodash("add")
        self.assertEqual(done.returncode, 1)
        self.assertIn("Cannot save", done.stderr)
        self.assertEqual(self.list.read_bytes(), before)

    def test_a_linked_list_stays_a_link(self):
        real = self.dir / "dotfiles.json"
        real.write_text("[]")
        self.list.symlink_to(real)
        self.run_nodash("add")
        self.assertTrue(self.list.is_symlink())
        self.assertEqual(len(json.loads(real.read_text())), 1)


@unittest.skipUnless(OLD, "NODASH_OLD is not set")
class SameAsBefore(Case):
    """The same keys in 1.0.5 and in the new version give the same picture."""

    FEW = [
        project("alpha", "/srv/alpha", "2025-12-01T10:20:30.123456789Z", "20.1.0"),
        project("Héllo wörld 日本語", "/srv/it's", "2025-11-01T10:20:30Z"),
        project("beta", "/srv/beta"),
        project("delta", "/srv/delta", None, "18"),
    ]
    MANY = [project(f"project-{i:03}", f"/srv/{i}", None, "20" if i % 3 else None) for i in range(60)]

    def compare(self, projects, keys=(), cols=80, rows=24, zone="UTC"):
        screens = []
        for program in (OLD, NODASH):
            self.save(projects)
            pane = self.open_nodash(program, cols, rows, TZ=zone)
            pane.keys(*keys)
            text = pane.settled()
            # The only intended difference: 1.0.5 offers Q while the letter goes into the search.
            lines = [re.sub(" +", " ", line.replace(" | Q quit", "")) if "exit search" in line else line for line in text.split("\n")]
            screens.append("\n".join(lines))
        self.assertEqual(*screens)

    def test_start(self):
        self.compare(self.FEW)

    def test_local_time(self):
        self.compare(self.FEW, zone="America/New_York")
        self.compare(self.FEW, zone="Asia/Kolkata")

    def test_selection(self):
        self.compare(self.FEW, ["Down", "Down"])
        self.compare(self.FEW, ["Down"] * 9 + ["Up"])

    def test_empty_list(self):
        self.compare([])

    def test_scrolling(self):
        self.compare(self.MANY, ["Down"] * 20, rows=16)
        self.compare(self.MANY, ["Down"] * 20 + ["Up"] * 5, rows=16)

    def test_search(self):
        self.compare(self.FEW, ["/"])
        self.compare(self.FEW, ["/", "A", "l"])
        self.compare(self.FEW, ["/", "z", "z"])
        self.compare(self.MANY, ["/", "3", "x", "BSpace", "Down"], rows=16)
        self.compare(self.MANY, ["/", "3", "Down", "Escape"], rows=16)

    def test_window_sizes(self):
        for cols, rows in ((80, 9), (120, 40), (200, 12), (62, 10)):
            with self.subTest(cols=cols, rows=rows):
                self.compare(self.FEW, cols=cols, rows=rows)

    def test_both_write_the_same_file(self):
        folder = self.dir / NASTY
        folder.mkdir()
        (folder / ".nvmrc").write_text("v20.3.0\n")
        files = []
        for program in (OLD, NODASH):
            self.save(self.FEW)
            self.run_nodash("add", program=program, cwd=folder)
            files.append(self.list.read_text())
        # 1.0.5 writes 0, 3, 6 or 9 digits of a second; the new version always writes 9.
        self.assertEqual(files[0].replace("30Z", "30.000000000Z"), files[1])

    def test_the_old_version_reads_the_new_file(self):
        folder = self.dir / NASTY
        folder.mkdir()
        self.fake_terminal("xterm")
        self.save([project("opened", folder), *self.FEW[2:]])
        pane = self.open_nodash()
        pane.keys("/", "o", "p", "Enter")
        wait_until(lambda: any(p["last_opened"] for p in self.saved()), "the time of opening")
        old = self.open_nodash(OLD)
        self.assertRegex(old.settled(), r"❯ 1\. opened - 20\d\d-")
        self.assertIn("4. " if len(self.saved()) > 3 else "3. ", old.text())


class Dashboard(Case):
    def test_small_windows_show_the_selected_project(self):
        self.save([project(f"p{i}") for i in range(30)])
        pane = self.open_nodash()
        pane.keys(*["Down"] * 12)
        for cols, rows in ((40, 12), (40, 8), (40, 7), (40, 4), (40, 3), (20, 9), (100, 30)):
            pane.resize(cols, rows)
            self.assertIn("❯ 13. p12", pane.settled(), (cols, rows))
        for cols, rows in ((3, 3), (1, 1), (200, 2), (80, 24)):
            pane.resize(cols, rows)
            pane.settled()
        self.assertIn("❯ 13. p12", pane.text())
        pane.keys("q")
        self.assertEqual(pane.exit_status(), 0)

    def test_names_cannot_control_the_terminal(self):
        self.save([project("evil\x1b]2;owned\x07\x1b[2J\x9b2Jname\nline", "/x", None, "\x1b[31m1")])
        pane = self.open_nodash()
        self.assertRegex(pane.settled(), r"❯ 1\. evil.*name.*line")
        self.assertNotIn("owned", tmux("display-message", "-p", "-t", pane.name, "#{pane_title}"))

    def test_looking_does_not_write_the_list(self):
        self.save([project("b"), project("a")])
        before = (self.list.read_bytes(), self.list.stat().st_mtime_ns)
        pane = self.open_nodash()
        pane.keys("Down", "/", "a", "Escape", "q")
        self.assertEqual(pane.exit_status(), 0)
        self.assertEqual((self.list.read_bytes(), self.list.stat().st_mtime_ns), before)

    def test_add_by_hand(self):
        folder = self.dir / "my app"
        folder.mkdir()
        (folder / ".nvmrc").write_text("22\n")
        pane = self.open_nodash()
        pane.keys("a")
        pane.wait("Project name:")
        pane.write("My App\n")
        pane.wait("Project path:")
        pane.write(f"{folder}\n")
        pane.wait("Node version detected: 22")
        pane.keys("Enter")
        pane.wait("❯ 1. My App (Node 22)")
        self.assertEqual(self.saved(), [project("My App", folder, None, "22")])
        pane.keys("a")
        pane.wait("Project name:")
        pane.keys("Enter")
        pane.wait("Nothing was added.")
        pane.keys("Enter")
        pane.wait("❯ 1. My App (Node 22)")
        pane.keys("q")
        self.assertEqual(pane.exit_status(), 0)
        self.assertEqual(len(self.saved()), 1)

    def test_the_terminal_is_restored(self):
        """After q, Ctrl-C, signals and a crash the shell has its settings and screen back."""
        ways = {
            "q": lambda p, pid: p.keys("q"),
            "ctrl-c": lambda p, pid: p.keys("C-c"),
            "SIGTERM": lambda p, pid: os.kill(pid, signal.SIGTERM),
            "SIGHUP": lambda p, pid: os.kill(pid, signal.SIGHUP),
            "SIGSEGV": lambda p, pid: os.kill(pid, signal.SIGSEGV),
            "SIGABRT": lambda p, pid: os.kill(pid, signal.SIGABRT),
        }
        self.save([project("one")])
        for name, leave in ways.items():
            with self.subTest(way=name):
                settings = self.dir / "stty"
                script = f'echo BEFORE; stty -g > {settings}.before; {NODASH} & echo $! > {self.dir}/pid; fg >/dev/null; stty -g > {settings}.after; echo AFTER; read -r line; echo "got $line"; sleep 60'
                pane = Pane(["/bin/bash", "-c", f"set -m\n{script}"], self.env, self.dir)
                pane.wait("❯ 1. one")
                leave(pane, int((self.dir / "pid").read_text()))
                screen = pane.wait("AFTER")
                self.assertIn("BEFORE", screen)
                self.assertNotIn("❯ 1. one", screen)
                self.assertEqual(Path(f"{settings}.before").read_text(), Path(f"{settings}.after").read_text())
                self.assertEqual(tmux("display-message", "-p", "-t", pane.name, "#{cursor_flag} #{alternate_on} #{mouse_any_flag}").strip(), "1 0 0")
                pane.write("typed\n")
                pane.wait("got typed")


class Opening(Case):
    def setUp(self):
        super().setUp()
        self.folder = self.dir / NASTY
        self.folder.mkdir()
        (self.folder / ".nvmrc").write_text("v20\n")
        # This comes before one of the system, which would download Node.js.
        (self.home / ".nvm").mkdir()
        (self.home / ".nvm/nvm.sh").write_text("# no nvm\n")

    def open_project(self, **env):
        self.save([project("other"), project("app", self.folder)])
        pane = self.open_nodash(**env)
        pane.keys("Down", "Enter")
        return pane

    def test_every_terminal(self):
        hints = {
            "kitty": {"KITTY_WINDOW_ID": "1"}, "alacritty": {"ALACRITTY_SOCKET": "/x"}, "wezterm": {"WEZTERM_EXECUTABLE": "/x"},
            "ghostty": {"TERM_PROGRAM": "ghostty"}, "xterm": {}, "gnome-terminal": {}, "konsole": {},
        }
        before = {"kitty": ["--hold", "--"], "wezterm": ["start", "--"], "gnome-terminal": ["--"]}
        for name in TERMINALS:
            with self.subTest(terminal=name):
                # `/usr/bin` may hold a real terminal, so the program sees only this folder.
                shutil.rmtree(self.bin)
                self.bin.mkdir()
                for tool in ("env", "mv", "bash"):
                    (self.bin / tool).symlink_to(shutil.which(tool))
                called = self.fake_terminal(name)
                self.open_project(PATH=str(self.bin), **hints[name])
                wait_until(called.exists, f"{name} to start")
                args = called.read_bytes().decode().split("\0")[:-1]
                self.assertEqual(args[:-1], before.get(name, ["-e"]) + ["/bin/bash", "-i", "-c"])
                wait_until(lambda: self.saved()[0]["last_opened"], "the time of opening")
                self.assertEqual((self.saved()[0]["name"], self.saved()[0]["node_version"]), ("app", "20"))
                self.assertRegex(self.saved()[0]["last_opened"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{9}Z$")

    def opened_in(self, shell, **env):
        """Opens the project with `shell` and runs what the terminal was asked to run."""
        called = self.fake_terminal("kitty")
        env = {"KITTY_WINDOW_ID": "1", "SHELL": str(shell), **env}
        pane = self.open_project(**env)
        try:
            wait_until(called.exists, "kitty to start")
        except AssertionError:
            raise AssertionError(pane.text()) from None
        argv = called.read_bytes().decode().split("\0")[2:-1]
        got = dict(line.split("=", 1) for line in Path(f"{called}.env").read_text().split("\0") if "=" in line)
        got = {k: v for k, v in got.items() if k not in ("_", "SHLVL", "TERM", "PWD", "OLDPWD")}
        inner = Pane(argv, got, self.dir)
        out = self.dir / "result"
        inner.settled()
        # The empty line answers zsh when it asks about "insecure directories", as on GitHub's Ubuntu.
        inner.write(f"\n/usr/bin/env -0 > {out}.tmp; pwd >> {out}.tmp; mv {out}.tmp {out}\n")
        try:
            wait_until(out.exists, "the shell")
        except AssertionError:
            raise AssertionError(inner.text()) from None
        *pairs, folder = out.read_bytes().decode().split("\0")
        self.assertEqual(folder, f"{self.folder}\n")
        self.assertEqual(list(self.dir.rglob("pwned")), [])
        return dict(p.split("=", 1) for p in pairs if "=" in p)

    def install_fake_nvm(self):
        (self.home / ".nvm/nvm.sh").write_text(FAKE_NVM)

    def test_bash(self):
        self.install_fake_nvm()
        (self.home / ".bashrc").write_text("export FROM_RC=yes\n")
        env = self.opened_in("/bin/bash")
        self.assertEqual((env.get("FAKE_NODE"), env.get("FROM_RC")), ("installed v20", "yes"))

    def test_a_shell_that_is_only_posix(self):
        if not shutil.which("dash"):
            self.skipTest("dash is not installed")
        self.install_fake_nvm()
        self.assertEqual(self.opened_in(shutil.which("dash")).get("FAKE_NODE"), "installed v20")

    def test_fnm(self):
        self.script("fnm", 'case "$1" in env) if [ -n "$FISH_VERSION" ] || [ "$2" = fish ]; then echo "set -gx FNM yes"; else echo "export FNM=yes"; fi ;; *) echo "$*" >> "$HOME/fnm-calls" ;; esac')
        env = self.opened_in("/bin/bash")
        self.assertEqual(env.get("FNM"), "yes")
        self.assertEqual((self.home / "fnm-calls").read_text(), "use\n")

    def test_fish(self):
        fish = os.environ.get("FISH") or shutil.which("fish")
        if not fish:
            self.skipTest("fish is not installed")
        config = self.home / ".config/fish"
        config.mkdir(parents=True)
        (config / "config.fish").write_text(FAKE_NVM_FISH + "set -gx FROM_RC yes\nset -U fish_greeting\n")
        env = self.opened_in(fish)
        self.assertEqual((env.get("FAKE_NODE"), env.get("FROM_RC")), ("installed v20", "yes"))

    def zsh(self):
        zsh = os.environ.get("ZSH") or shutil.which("zsh")
        if not zsh:
            self.skipTest("zsh is not installed")
        return zsh

    def test_zsh(self):
        self.install_fake_nvm()
        (self.home / ".zshenv").write_text("export FROM_ENV=yes\n")
        (self.home / ".zshrc").write_text("export FROM_RC=yes\n")
        env = self.opened_in(self.zsh())
        self.assertEqual((env.get("FAKE_NODE"), env.get("FROM_RC"), env.get("FROM_ENV")), ("installed v20", "yes", "yes"))
        self.assertNotIn("ZDOTDIR", env)
        self.assertEqual(list(self.tmp.iterdir()), [])

    def test_zsh_with_its_own_folder(self):
        config = self.home / "z's config"
        config.mkdir()
        (config / ".zshrc").write_text("export FROM_RC=yes\n")
        env = self.opened_in(self.zsh(), ZDOTDIR=str(config))
        self.assertEqual((env.get("FROM_RC"), env.get("ZDOTDIR")), ("yes", str(config)))
        self.assertEqual(list(self.tmp.iterdir()), [])

    def test_the_zsh_folder_is_private(self):
        called = self.fake_terminal("kitty")
        self.open_project(KITTY_WINDOW_ID="1", SHELL="/bin/zsh")
        wait_until(called.exists, "kitty to start")
        (folder,) = self.tmp.iterdir()
        self.assertRegex(folder.name, r"^nodash-zsh-[0-9a-f]{32}$")
        self.assertEqual(stat.S_IMODE(folder.stat().st_mode), 0o700)

    def failed(self, message, **env):
        self.save([project("app", self.folder)])
        before = self.list.read_bytes()
        pane = self.open_nodash(**env)
        pane.keys("Enter")
        self.assertIn("❯ 1. app", pane.wait(message))
        self.assertEqual(self.list.read_bytes(), before)
        self.assertEqual(list(self.tmp.iterdir()), [])
        pane.keys("/", "a")
        pane.wait("Projects (1/1)")
        pane.keys("Escape", "q")
        self.assertEqual(pane.exit_status(), 0)

    def test_a_failed_open_is_shown_and_nodash_goes_on(self):
        self.failed("No suitable terminal emulator found", PATH=str(self.bin))
        self.failed("kitty not found", PATH=str(self.bin), KITTY_WINDOW_ID="1")
        self.script("kitty", "exit 3")
        self.failed("kitty stopped at once", KITTY_WINDOW_ID="1")
        self.failed("kitty stopped at once", KITTY_WINDOW_ID="1", SHELL="/bin/zsh")

    def test_a_missing_folder_is_shown(self):
        self.folder = self.dir / "gone"
        self.failed("This folder does not exist: /", KITTY_WINDOW_ID="1")

    def test_the_terminal_outlives_nodash(self):
        self.script("kitty", f"echo $$ > {self.dir}/kitty-pid; exec sleep 60")
        pane = self.open_project(KITTY_WINDOW_ID="1")
        wait_until(lambda: self.saved()[0]["last_opened"], "the time of opening")
        pid = int((self.dir / "kitty-pid").read_text())
        self.assertNotEqual(os.getsid(pid), os.getsid(pane.pid()))  # so closing the window spares it
        pane.keys("q")
        self.assertEqual(pane.exit_status(), 0)
        os.kill(pid, 0)
        os.kill(pid, signal.SIGKILL)


class Update(Case):
    """`nodash update` on a copy of the program, with a fake curl."""

    def setUp(self):
        super().setUp()
        folder = self.dir / "installed"
        folder.mkdir()
        self.program = folder / "nodash"
        shutil.copy(NODASH, self.program)
        self.before = self.program.read_bytes()
        self.release = self.dir / "release"
        self.release.mkdir()
        self.publish("v2.1.0")
        self.script("curl", f'''
echo "$*" >> {self.dir}/curl-calls
out=""; for a in "$@"; do [ "$last" = -o ] && out=$a; last=$a; done
case "$last" in
  https://api.github.com/repos/MemerGamer/nodash/releases/latest) cat {self.release}/latest ;;
  https://github.com/MemerGamer/nodash/releases/download/*)
    file={self.release}/$(basename "$last"); [ -f "$file" ] || {{ echo "curl: (22) error: 404" >&2; exit 22; }}
    ls -ld "$(dirname "$out")" >> {self.dir}/folders; cp "$file" "$out" ;;
  *) exit 1 ;;
esac''')
        self.script("pacman", "exit 1")
        self.script("sudo", f'echo "$*" >> {self.dir}/sudo-calls; exit 1')

    def publish(self, tag, content=b"#!/bin/sh\necho new\n", checksum=None):
        name = f"nodash-linux-{tag if tag.startswith('v') else 'v' + tag}"
        (self.release / "latest").write_text(json.dumps({"tag_name": tag, "name": "x"}))
        (self.release / name).write_bytes(content)
        (self.release / "SHA256SUMS").write_text(f"{checksum or hashlib.sha256(content).hexdigest()}  {name}\n")

    def update(self):
        done = self.run_nodash("update", program=self.program)
        self.assertEqual(list(self.tmp.iterdir()), [], "a temporary folder stayed behind")
        self.assertEqual([p.name for p in self.program.parent.iterdir()], ["nodash"])
        return done

    def refused(self, message):
        done = self.update()
        self.assertEqual(done.returncode, 1)
        self.assertIn(message, done.stderr)
        self.assertEqual(self.program.read_bytes(), self.before)

    def test_installs_a_new_release(self):
        done = self.update()
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertIn("Updated successfully to v2.1.0", done.stdout)
        self.assertEqual(subprocess.run([self.program], capture_output=True, text=True).stdout, "new\n")
        self.assertEqual(stat.S_IMODE(self.program.stat().st_mode), 0o755)
        self.assertTrue((self.dir / "folders").read_text().startswith("drwx------"))
        for call in (self.dir / "curl-calls").read_text().splitlines():
            self.assertIn("--proto =https", call)

    def test_the_same_or_an_older_release_changes_nothing(self):
        for tag in ("v2.0.0", "2.0.0", "v1.0.5", "1.9.9"):
            self.publish(tag)
            done = self.update()
            self.assertEqual(done.returncode, 0)
            self.assertIn("already running the latest version", done.stdout)
            self.assertEqual(self.program.read_bytes(), self.before)

    def test_refuses_a_wrong_or_missing_checksum(self):
        self.publish("v2.1.0", checksum="0" * 64)
        self.refused("does not match its published checksum")
        (self.release / "SHA256SUMS").write_text("nothing here\n")
        self.refused("no checksum")
        (self.release / "SHA256SUMS").write_bytes(b"\xff\xfe\x00")
        self.refused("damaged")
        (self.release / "SHA256SUMS").unlink()
        self.refused("404")

    def test_refuses_a_strange_answer(self):
        for answer in ("", "<html>", '{"tag_name": "../../x"}', '{"message": "rate limit"}'):
            (self.release / "latest").write_text(answer)
            self.refused("nodash: ")

    def test_leaves_a_program_of_pacman_alone(self):
        self.script("pacman", f'[ "$*" = "-Qoq -- {self.program}" ] && echo nodash-bin')
        done = self.update()
        self.assertEqual(done.returncode, 0)
        self.assertIn("yay -Syu nodash-bin", done.stdout)
        self.assertEqual(self.program.read_bytes(), self.before)

    @unittest.skipIf(os.geteuid() == 0, "root may write everywhere")
    def test_uses_sudo_for_a_folder_of_someone_else(self):
        self.program.parent.chmod(0o555)
        self.addCleanup(self.program.parent.chmod, 0o755)
        self.refused("sudo could not replace")
        call = (self.dir / "sudo-calls").read_text()
        self.assertRegex(call, rf"^install -m 755 -- \S+/nodash-linux-v2.1.0 {re.escape(str(self.program))}\n$")
        self.script("sudo", f'chmod 755 {self.program.parent}; "$@"')
        self.assertEqual(self.update().returncode, 0)
        self.assertEqual(self.program.read_bytes(), b"#!/bin/sh\necho new\n")


class Install(Case):
    """`install.sh` with a fake curl."""

    NAME = "nodash-linux-v2.0.0"

    def install(self, checksum=None, sums=None):
        release = self.dir / "release"
        release.mkdir(exist_ok=True)
        shutil.copy(NODASH, release / self.NAME)
        checksum = checksum or hashlib.sha256(NODASH.read_bytes()).hexdigest()
        (release / "SHA256SUMS").write_text(sums if sums is not None else f"{checksum}  {self.NAME}\n")
        self.script("curl", f'cp "{release}/$(basename "$4")" "$6"; [ "$1 $2 $3 $5" = "-fsSL --proto =https -o" ]')
        self.target = self.dir / "nodash"
        script = Path(__file__).parent.parent / "install.sh"
        done = subprocess.run(["bash", script], env={**self.env, "NODASH_INSTALL_PATH": str(self.target)}, cwd=self.dir, capture_output=True, text=True)
        self.assertEqual(list(self.tmp.iterdir()), [])
        return done

    def test_installs(self):
        done = self.install()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.target.read_bytes(), NODASH.read_bytes())
        self.assertEqual(self.run_nodash("version", program=self.target).stdout, "nodash version: v2.0.0\n")

    def test_refuses_a_wrong_or_missing_checksum(self):
        for case in ({"checksum": "0" * 64}, {"sums": ""}, {"sums": "x\n"}):
            self.assertEqual(self.install(**case).returncode, 1)
            self.assertFalse(self.target.exists())


if __name__ == "__main__":
    unittest.main()
