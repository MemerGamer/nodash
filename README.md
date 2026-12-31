# nodash

[![BloodPkg](https://bloodpkg.org/badge/memergamer/nodash.svg)](https://bloodpkg.org/pkg/memergamer/nodash/)

![demo.png](demo.png)

`nodash` is a modern terminal-based project launcher and manager for nvm node projects — fast, minimal, and written in [Blood](https://github.com/anomalyco/blood).

Easily manage and open your most-used dev projects with a slick TUI interface.

> [!NOTE]
> Versions up to 1.0.5 were written in Rust. Since 2.0.0, nodash is written in Blood, a young
> language that is still **pre-alpha**: it changes often, and its compiler and libraries have seen
> far less use than those of Rust. nodash pins the exact compiler version and is tested end to end
> for this reason. If something breaks, please
> [open an issue](https://github.com/MemerGamer/nodash/issues). The Rust version stays available as
> [v1.0.5](https://github.com/MemerGamer/nodash/tree/v1.0.5), and both use the same project list.

---

## ✨ Features

- **Launch projects** with a single keypress, auto-loading Node.js version managers (nvm/fnm).
- **Project Management**: Add current directories, store and retrieve projects efficiently.
- **Node.js Version Display**: Shows the Node.js version specified in `.nvmrc` files.
- **Intelligent Sorting**: Projects are automatically sorted by their "last opened" date, with the most recent at the top.
- **Quick Search**: Filter projects instantly by name or path.
- **Clean TUI**: A modern, minimalist text-user interface designed for clarity and theme compatibility.
- **Self-Updating**: Keep `nodash` up-to-date directly from GitHub releases; every download is checked against its published checksum.
- **Minimal footprint**: One small program that needs nothing but glibc.

---

## ✅ Supported Terminals & Shells

### 🖥️ Terminal Support

When launching a project, `nodash` opens a new terminal window. Terminal detection and fallback order:

**Preferred terminals:**

- [Kitty](https://sw.kovidgoyal.net/kitty/)
- [Alacritty](https://alacritty.org/)
- [WezTerm](https://wezfurlong.org/wezterm/)
- [Ghostty](https://ghostty.org/)

**Fallbacks (in order):**

1. `xterm`
2. `gnome-terminal`
3. `konsole`

> **Note:**
>
> - The terminal must be available in your `PATH`.
> - Termux and other mobile environments are **not supported**.
> - For Kitty, WezTerm, Ghostty, and fallback terminals, `nodash` suppresses startup messages for a clean TUI launch.

---

### 🐚 Shell Support

`nodash` works seamlessly with the following shells:

- **Bash** (and other POSIX shells)
- **Zsh**
- **Fish**

When opening a project, `nodash` will:

- Automatically activate the Node.js version specified in your `.nvmrc` file.
- Use [NVM](https://github.com/nvm-sh/nvm) if available, or fall back to [FNM](https://github.com/Schniz/fnm) if not.

---

## 📥 Installation

### General GNU/Linux

To install the latest version:

```bash
curl -sSL https://raw.githubusercontent.com/MemerGamer/nodash/main/install.sh | bash
```

> Requires an x86-64 PC with glibc 2.35 or newer (such as Ubuntu 22.04 or Debian 12), `curl`, and
> `sudo` to install the program to `/usr/local/bin`. The script checks the download against the
> checksum of the release.

### Arch Linux

```bash
yay nodash-bin
```

---

## 🚀 Usage

```bash
nodash
```

This command opens the interactive TUI dashboard.

### 🛠 Commands

You can also use `nodash` with direct commands:

```bash
nodash help
```

Display all available commands and interactive controls.

```bash
nodash add
```

Adds the current working directory as a new project in your `nodash` list. It will attempt to detect the Node.js version from a `.nvmrc` file if present.

```bash
nodash update
```

Check for updates and self-update the binary to the latest version. If `pacman` installed nodash, this
command only tells you how to update it: `yay -Syu nodash-bin`.

### Interactive Controls (within the TUI)

- **↑/↓**: Navigate through the project list
- **Enter**: Open the selected project in a new terminal, automatically applying NVM/FNM version.
- **A**: Add a new project (prompts for name and path)
- **/**: Enter search mode to filter projects by name or path
- **Esc**: Exit search mode and clear the search query
- **Q**: Quit the application

---

## 🔧 Building from Source

You need [Blood](https://github.com/anomalyco/blood) 0.0.25 and Clang 16 or newer. Blood changes
from week to week, so other versions may refuse the code.

```bash
blood build -o nodash
```

This makes a program for processors from about 2013 on (Haswell and newer). For a program that runs on
every x86-64 processor, like the released one:

```bash
BLOOD_CPU=generic blood build -o nodash
```

You can move it to a directory in your `PATH` for easy access:

```bash
sudo install -m 755 nodash /usr/local/bin/
```

### Tests

```bash
blood check && blood lint && blood test
NODASH=./nodash python3 e2e/test_nodash.py
```

The second line runs the program in a real terminal. It needs `tmux`, and also tests the shells `bash`,
`dash`, `zsh` and `fish` where they are installed. It opens no windows and leaves your project list alone.

[docs/BENCHMARK.md](docs/BENCHMARK.md) compares nodash 2.0.0 with the Rust version.

---

## 🛡 License

MIT License © 2025 [MemerGamer](https://github.com/MemerGamer)

---

## 🙌 Contributing

PRs and feedback welcome! Feel free to [open an issue](https://github.com/MemerGamer/nodash/issues) or submit a pull request.
