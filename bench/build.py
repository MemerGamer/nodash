#!/usr/bin/env python3
"""Compares building: from nothing, after a change of one line, and the tests.

    python3 bench/build.py --rust FOLDER --blood FOLDER

FOLDER is a checkout of nodash 1.0.5 and of this version. Both are copied to a temporary folder, so
nothing in them changes. The Rust packages must be downloaded already (`cargo fetch`); this script
downloads those of Blood. Both compilers use every processor core and come with their standard
library compiled. "From nothing" compiles the packages that each program uses, but does not download
them. Blood shares compiled code between projects in the cache folder of the user, so every build
from nothing gets a new cache folder with just the packages in it.
"""

import argparse
import os
import shutil
import statistics
import subprocess
import tempfile
import time


def run(argv, folder, **env):
    start = time.perf_counter()
    done = subprocess.run(["nice", "-n", "5", *argv], cwd=folder, env={**os.environ, **env}, capture_output=True, text=True)
    if done.returncode:
        raise SystemExit(f"{argv} failed:\n{done.stdout}{done.stderr}")
    return time.perf_counter() - start


def change(file, old, count):
    with open(file) as f:
        text = f.read()
    assert old in text, file
    with open(file, "w") as f:
        f.write(text.replace(old, old + "!" * count, 1))


def show(name, values):
    print(f"  {name}: {statistics.median(values):.2f} s [{min(values):.2f} to {max(values):.2f}], n={len(values)}", flush=True)


def main():
    options = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    options.add_argument("--rust", required=True)
    options.add_argument("--blood", required=True)
    options = options.parse_args()
    with tempfile.TemporaryDirectory(prefix="nodash-build-") as folder:
        rust, blood = os.path.join(folder, "rust"), os.path.join(folder, "blood")
        skip = shutil.ignore_patterns("target", ".git", "*.png")
        shutil.copytree(options.rust, rust, ignore=skip)
        shutil.copytree(options.blood, blood, ignore=skip)
        target, store = os.path.join(folder, "target"), os.path.join(folder, "store")
        cargo = ["cargo", "build", "--release", "--offline"]
        build = ["blood", "--db", store, "build", "-o", os.path.join(folder, "nodash")]
        test = ["blood", "--db", store, "test"]
        packages, cache = os.path.join(folder, "packages"), os.path.join(folder, "cache")
        rust_env, blood_env = {"CARGO_TARGET_DIR": target}, {"BLOOD_CPU": "generic", "XDG_CACHE_HOME": cache}
        run(["blood", "pkg", "fetch"], blood, XDG_CACHE_HOME=packages)
        times = {}

        def note(name, seconds):
            times.setdefault(name, []).append(seconds)

        def forget():
            for old in (target, store, cache):
                shutil.rmtree(old, ignore_errors=True)
            shutil.copytree(packages, cache, symlinks=True)

        for _ in range(3):
            forget()
            note("from nothing, rust", run(cargo, rust, **rust_env))
            note("from nothing, blood", run(build, blood, **blood_env))
        for i in range(1, 6):
            change(os.path.join(rust, "src/tui.rs"), "Add New Project", i)
            note("one line changed, rust", run(cargo, rust, **rust_env))
            change(os.path.join(blood, "src/main.blood"), "Add New Project", i)
            note("one line changed, blood", run(build, blood, **blood_env))
        forget()
        note("all unit tests from nothing, blood", run(test, blood, **blood_env))
        for i in range(3):
            change(os.path.join(blood, "src/project.blood"), "Fix it or move it away", i + 1)
            note("unit tests after a change, blood", run(test, blood, **blood_env))
        for name, values in times.items():
            show(name, values)


if __name__ == "__main__":
    main()
