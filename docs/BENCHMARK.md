# nodash 2.0.0 (Blood) compared with 1.0.5 (Rust)

Measured on 28 December 2026. **In daily use you will not feel a difference**: both versions show the
first picture in under a millisecond with a normal list. The new version does nothing at all while it
waits, and stays fast with thousands of projects.

Most of the gains come from how the program was rewritten, not from the language. Version 1.0.5 builds
every row of the list for every picture, and draws five pictures a second even when nothing happens.
Version 2.0.0 builds only the rows on the screen, and draws only after a key. A Rust version with the
same changes would gain about as much.

## Results

The middle value of all runs, and in brackets the range of the middle half of them.

| | Rust 1.0.5 | Blood 2.0.0 | Better |
|---|---|---|---|
| Program as built | 1,428,912 bytes | 1,429,896 bytes | same |
| Published program | 1,511,712 bytes | 1,429,896 bytes | Blood, 5 % |
| Program without symbols | 1,091,992 bytes | 1,429,896 bytes | **Rust, 24 %** |
| Newest glibc it needs (published) | 2.39 | 2.34 | Blood |
| `nodash version` | 0.44 ms [0.43 to 0.46] | 0.33 ms [0.32 to 0.35] | Blood, not noticeable |
| First picture, 4 projects | 0.68 ms [0.66 to 0.73] | 0.54 ms [0.52 to 0.59] | Blood, not noticeable |
| First picture, 1,000 projects | 1.61 ms [1.57 to 1.78] | 0.75 ms [0.72 to 0.90] | Blood, not noticeable |
| First picture, 10,000 projects | 9.68 ms [9.50 to 9.84] | 2.99 ms [2.89 to 3.13] | Blood, not noticeable |
| Search key, 4 projects | 0.14 ms [0.12 to 0.15] | 0.11 ms [0.08 to 0.16] | same |
| Search key, 10,000 projects | 4.23 ms [2.56 to 4.41] | 0.17 ms [0.13 to 0.20] | Blood, not noticeable |
| Arrow key, 10,000 projects | 4.23 ms [4.17 to 4.36] | 0.12 ms [0.10 to 0.13] | Blood, not noticeable |
| Memory (RSS), 4 projects | 3.51 MiB [3.50 to 3.52] | 3.60 MiB [3.60 to 3.61] | Rust, 3 % |
| Memory (RSS), 1,000 projects | 4.12 MiB [4.12 to 4.16] | 3.77 MiB [3.77 to 3.78] | Blood, 8 % |
| Memory (RSS), 10,000 projects | 9.92 MiB [9.91 to 9.93] | 6.54 MiB [6.54 to 6.55] | Blood, 34 % |
| Own memory (PSS), 4 projects | 1.33 MiB [1.32 to 1.35] | 1.52 MiB [1.52 to 1.52] | **Rust, 13 %** |
| Own memory (PSS), 10,000 projects | 7.74 MiB [7.73 to 7.75] | 4.46 MiB [4.46 to 4.47] | Blood, 42 % |
| Processor time while idle, 4 projects | 0.51 ms per second | 0 | Blood |
| Processor time while idle, 10,000 projects | 21.02 ms per second (2 %) | 0 | Blood |
| Wake-ups while idle | 5 per second | 0 | Blood |
| Build from nothing | 5.52 s | 3.61 s | Blood |
| Build after a change of one line | 0.61 s | 0.55 s | same |
| All unit tests, from nothing | has none | 2.28 s | |
| Unit tests after a change | has none | 1.39 s | |
| Lines of code (no comments, no blank lines, no tests) | 889 | 858 | same |
| Packages it uses, with those that they use | 81 | 6 | Blood |

The highest and the idle RSS are the same for both programs at every size.

## What the numbers do not show

- **Maturity.** Blood is pre-alpha, changes every week and has unaudited parts. Rust and its packages are
  used and checked by very many people. No number here makes up for that.
- **Packages.** Six packages instead of 81 is less code from strangers, but much of what the Rust version
  gets from packages (JSON, dates, folders) comes with the standard library of Blood.
- **Lines.** The new version also does more: checksums, checks for pacman, locking, clear errors.
- **Other PCs.** All numbers are from one fast PC with everything already in memory.

## Method

- AMD Ryzen 7 5800X (8 cores, 16 threads), governor `performance`, 32 GB, CachyOS, Linux 7.4.0.
- Rust: commit `56090c5`, rustc 1.100.0, `cargo build --release`. Blood: this version, Blood 0.0.25,
  `BLOOD_CPU=generic`, the file that GitHub Actions built on Ubuntu 22.04. Both run on every x86-64
  processor. The published 1.0.5 file has older packages than that commit; its speed and memory are within
  5 % of the values above.
- Builds for Haswell processors were measured too. They change none of the results by more than a few
  percent, for both languages.
- The two programs take turns, each in its own pseudo-terminal of 80 by 24 characters, with a temporary
  home folder. The first run of a kind is not counted.
- "First picture" ends when the last corner of the picture has arrived. A key ends with the last piece of
  output before 30 ms of silence. A real terminal adds its own time to show the picture.
- `schedstat` of the kernel gives the processor time.
- A build from nothing compiles the packages too, but does not download them, and has an empty cache.
  Building Blood programs also needs Clang. Both use all cores.

Repeat it with:

```bash
python3 bench/run.py rust=./nodash-1.0.5 blood=./nodash-linux-v2.0.0
python3 bench/build.py --rust ../nodash-1.0.5-source --blood .
```
