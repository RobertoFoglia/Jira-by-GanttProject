# Installation

Jira by GanttProject runs on **macOS, Linux and Windows**. You need:

| What | Why |
|---|---|
| [uv](https://docs.astral.sh/uv/) | installs the right Python (3.12 or later) and the dependencies, and runs the tool |
| [GanttProject](https://www.ganttproject.biz/) 3.3 | where you plan; the `.gan` files are its files |
| git | to download the project (or download the ZIP from GitHub) |
| a Jira **Data Center** reachable from your machine (VPN, if needed) | the tool reads it with REST API v2 |
| a Jira **Personal Access Token** | Profile → Personal Access Tokens → Create token |
| Google Chrome (optional) | only to run the viewer page tests; the viewer works in any modern browser |

The browser viewer and the demo need neither GanttProject nor Jira.

## macOS

```bash
brew install uv git                       # or the installers of uv and git
brew install --cask ganttproject          # or the .dmg from ganttproject.biz, into /Applications
git clone https://github.com/RobertoFoglia/Jira-by-GanttProject.git
cd Jira-by-GanttProject
uv sync
```

- GanttProject is looked for in `/Applications/GanttProject.app`.
- The token goes to the **Keychain**.

## Linux

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh     # uv, in ~/.local/bin
sudo apt install git                                # Debian and Ubuntu; Fedora: sudo dnf install git
git clone https://github.com/RobertoFoglia/Jira-by-GanttProject.git
cd Jira-by-GanttProject
uv sync
```

**GanttProject**: install the `.deb` from [ganttproject.biz](https://www.ganttproject.biz/download), or the ZIP
unpacked into `/opt/ganttproject`. The tool looks for:

1. a `ganttproject` command on the PATH (the `.deb` installs it);
2. `/opt/ganttproject/ganttproject`;
3. `/usr/share/ganttproject/ganttproject`.

Anywhere else, set `JIRA_GANTT_GANTTPROJECT_APP` in `.env` (see [Configuration](configuration.md)).

**The token** goes to the **Secret Service**: GNOME Keyring or KWallet, present on every desktop. On a server without
a desktop, install a keyring backend first (for example `gnome-keyring`), otherwise `token set` has nowhere to save
it.

## Windows

In PowerShell:

```powershell
winget install astral-sh.uv               # or: powershell -c "irm https://astral.sh/uv/install.ps1 | iex"
winget install Git.Git
git clone https://github.com/RobertoFoglia/Jira-by-GanttProject.git
cd Jira-by-GanttProject
uv sync
```

**GanttProject**: install it with the installer from [ganttproject.biz](https://www.ganttproject.biz/download). The tool
looks for `ganttproject.exe` (or `ganttproject.bat`) in `C:\Program Files\GanttProject*\` and
`C:\Program Files (x86)\GanttProject*\`, the most recent version first. Anywhere else, set
`JIRA_GANTT_GANTTPROJECT_APP` in `.env`.

**The token** goes to the **Credential Manager**.

**Turn on Developer Mode** (Settings → System → For developers). Each stream folder has a
`<slug>-latest.gan`, a symbolic link to the latest version, and Windows creates links only with Developer Mode on (or
as administrator). Without it everything still works: every run warns that the link was not updated, and `open` and
`view` open the latest version file directly.

## Connect to Jira (every system)

1. **Settings**: copy the template and set the URL of your Jira.

   ```bash
   cp .env.example .env              # Windows: copy .env.example .env
   ```

   ```ini
   JIRA_GANTT_JIRA_URL=https://jira.example.com
   ```

2. **Token**: paste it when asked. It is checked on Jira and saved in the system keyring, never in a file.

   ```bash
   uv run jira-by-ganttproject token set
   ```

3. **Check**: the answer is your Jira name.

   ```bash
   uv run jira-by-ganttproject token check
   # Token valid. Jira user: Laura Bianchi
   ```

## Check the installation

```bash
uv run jira-by-ganttproject --version
uv run jira-by-ganttproject view --streams-dir docs/demo/streams     # the demo opens in the browser
```

Then follow [Getting started](getting-started.md).

## Optional: a command available everywhere

`uv run` works inside the project folder. To have the command in any terminal:

```bash
uv tool install --editable .
jira-by-ganttproject --version
```

The streams folder is relative to where you run the command (`./streams` by default). Set `JIRA_GANTT_STREAMS_DIR` to
an absolute path in your environment so every terminal finds the same streams.

## Updating

```bash
git pull
uv sync
```

Your streams, `.env` and token are untouched: `streams/` and `.env` are ignored by git.

## Uninstalling

```bash
uv run jira-by-ganttproject token delete     # removes the token from the system keyring
```

Then delete the project folder. Keep `streams/` if you want the history of your streams.
