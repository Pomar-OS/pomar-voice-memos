[🇧🇷 Português](README.md) · 🇺🇸 English

# Pomar Recorder

The macOS Voice Memos: record with one click, listen, trim and organize recordings in folders.

Part of **[Pomar OS](https://github.com/Pomar-OS/pomar-os)**, which brings the Mac way of working to any computer running Ubuntu 24.04, especially old Macs. Development happens in `pomar-os`; this repository is a copy synced on every release, for anyone who wants to study or reuse just this program. The interface is in Brazilian Portuguese (in Pomar OS this app is called **Gravador**).

![Recorder](https://raw.githubusercontent.com/Pomar-OS/pomar-os/main/docs/imagens/gravador.webp)

## What it does

- The red button records right away, with a live waveform and timer; Pause, Resume and Done
- List with title, date and duration; double-click to rename; search by title
- Waveform with a time ruler and playhead; drag to listen from anywhere; ±15 s
- Speed from 0.5× to 2×, Skip Silence and Enhance Recording (less noise, even volume)
- Edit: Trim or Delete a section with the yellow handles, and Replace by recording over it
- Folders, Favorites and Recently Deleted (30 days, with Recover)
- Drag a recording to the Desktop or Files, or save a copy as .m4a
- Records through PipeWire (pw-record); tells you clearly when there is no microphone

## Shortcuts

| Shortcut | What it does |
|---|---|
| ⌘N | new recording |
| Space | play / pause (while recording: pause) |
| ⌘← / ⌘→ | back / forward 15 s |
| ⌘⌫ | delete (goes to Recently Deleted) |
| ⌘E | edit recording |
| ⌘↩ | rename |
| ⌘D | duplicate |
| ⇧⌘N | new folder |
| ⇧⌘. / ⇧⌘, | faster / slower |
| ⌃⌘S | show / hide the sidebar |

## Use

The easiest way is to install the whole of Pomar OS: see the [install guide](https://github.com/Pomar-OS/pomar-os/blob/main/docs/INSTALL.en.md).

To study or run just this program on Ubuntu 24.04 with KDE Plasma 5, the code is in `src/` (with `src/comum/`, the library shared by the apps). Dependencies for each app are listed in step `75-macos.sh` of pomar-os.

The names shown on screen come from the brand package (`src/comum/marca.py`).

## Tests

The `teste_*.py` files run headless (`QT_QPA_PLATFORM=offscreen`) with fake data and services.

## License and authors

GPL-3.0. Created by **Alan Grossi** and **Claude** (Anthropic), 2026.

