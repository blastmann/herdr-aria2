# herdr-aria2 · Violet Pulse

[简体中文](README.md) · **English**

Violet Pulse is a native aria2 panel for Herdr App. Monitor a remote queue, add links in batches and manage downloads beside your terminal. The RPC token stays on the aria2 host.

The chart shows the last five minutes of download speed in purple and upload speed in orange. Segmented bars show each task’s progress. The panel refreshes every two seconds while the window is visible. The footer shows how long the latest RPC status query took.

## Screenshots

| Downloads | Recycle bin |
| --- | --- |
| [![Speed chart, task categories and segmented progress bars](docs/dashboard.png)](docs/dashboard.png) | [![Recycle bin showing file counts, sizes and restore and delete controls](docs/bin.png)](docs/bin.png) |

Both screenshots were captured in Herdr App with `herdr-app shot` using the built-in **DEMO** data. Click either image to view it at full size.

## Try the panel

You need Herdr App, the `herdr-app` command on your PATH and Python 3.10 or later. The UI checks ran on Herdr App 0.1.21. Run these commands from the repository root. On Linux and macOS, use `python3` if needed.

```sh
python install.py
python check.py
```

The first command checks the Mod and prints the installation path. The second checks 18 UI states. Herdr may generate local type definitions in the source directory during these checks.

The installer creates `mods/herdr-aria2` and stops if the directory already exists. Before upgrading, close the old pane and move the existing Mod directory and client configuration to a backup location outside `mods`.

```sh
python install.py --install
```

Select a terminal and search for **Violet Pulse** in the command palette, or run the following command once. Each invocation opens a new pane on the right.

```sh
herdr-app do pane.split --direction right --mod herdr-aria2
```

Without a client configuration, the panel starts in **DEMO** mode using sample data and makes no connection to aria2. Close and reopen the pane after adding the configuration. If you already have a configuration from an earlier version, check its fields against the examples below.

## Connect to an existing aria2 service

1. Connect Herdr to the Linux host running aria2. Use `hc ls` to find its machine name. The host needs Python 3.10 or later. The account Herdr uses must be able to read the aria2 configuration and reach the local HTTP JSON-RPC service.
2. On that host, create `~/.config/herdr-aria2/host.json` using [host.example.json](examples/host.example.json). Set `aria2Config` to the path of an existing file containing the `rpc-secret=` setting and set `port` to the RPC port. For containers, use a configuration path accessible from the host and the port mapped to the host. The bridge connects only to `127.0.0.1`. Keep RPC off the public internet.
3. On the desktop, create `~/.config/herdr-app/herdr-aria2.json` using [client.example.json](examples/client.example.json). If you set `HERDR_APP_HOME`, put the file in that directory. Set `machine` to the Herdr machine name. Keep the RPC token out of the client configuration.
4. Open the panel and verify the **READ ONLY** indicator, task counts and speeds. Once you have confirmed the target service, you can enable writes. Set `allowWrites` to `true` on the host and `readOnly` to `false` on the client. Both settings are required for **LIVE** mode.
5. Uploading torrent files also requires Python and OpenSSH on the desktop. Set `localPython` to the Python executable and `sshAlias` to a trusted SSH alias for the **same host and user**. Verify the host key and test non-interactive login first. Omit the alias to disable uploads. Other operations use Herdr’s remote execution channel.

## Keyboard shortcuts

| Key | Action |
| --- | --- |
| a | Open the add panel. Paste one HTTP(S) or BTIH magnet link per line. You can also select multiple .torrent files in the same batch. |
| h / l | Switch between Active, Queued, Done and Failed. |
| j / k | Move the selection down or up. |
| p | Pause or resume the selected task. |
| d | Remove a task or record. Choose **Keep files** to leave downloaded files on disk. |
| b | Open the recycle bin. Press r to refresh, or Esc or b to go back. |
| c | In Done, clear the listed completion records and keep the files. |
| t | In Failed, retry from an available source and keep the original failure record. |
| r / ? / Esc | Refresh, show help, or cancel and return to the previous view or terminal. |

Each batch accepts up to 50 items. Each torrent file can be up to 8 MiB. Queued shows the first 100 waiting tasks. Done and Failed draw from the 100 most recent stopped tasks.

Retries need an available source URL, torrent file or info hash. They may lose custom request headers and cannot renew expired credentials. A batch can partially succeed, so check the queue before retrying.

## File recovery

File recovery is **off by default**. Verify your path mapping and backups before enabling it. On the host, set `rpcDirectory` to the absolute download path as aria2 sees it and `downloadRoot` to the corresponding directory on the host. These paths usually match on a native installation. Use a dedicated download directory. Avoid mapping the filesystem root or a shared library. Then set `allowTrash` to `true`.

When you choose **Trash files…** and confirm, the panel stops any active task being removed and moves eligible files into a separate `.herdr-trash-*` directory under the download root. It preserves relative paths. **Moving files to the bin does not free disk space.** The bridge rejects paths outside the download directory, symbolic links, hard links and files it detects as shared. RPC calls and file moves are separate operations. If an operation fails, check both the queue and the bin.

### Manage the recycle bin

Press **b** or click **Bin** to see when each entry was moved, how many files it contains and how much space it uses. The panel only manages private directories owned by the current user that match the Mod’s naming pattern. It reports how many entries failed the safety checks and skips them. The client must permit writes. The host must enable both `allowWrites` and `allowTrash` and have a valid `downloadRoot`.

- **Restore…** lists the files for review and restores them to their original relative paths. It leaves existing files untouched and does not restart downloads. Restoration uses hard links and requires support for them on the same filesystem. Resolve any name conflicts, then refresh the bin.
- **Delete…** permanently removes one entry. **Empty bin…** permanently removes all eligible entries in the confirmation list. Both actions require confirmation and cannot be undone. If the list changes before the bin is emptied, refresh and confirm again.
- **Auto · Off** leaves automatic cleanup disabled. Once you opt in, the running panel checks hourly and skips checks during interactions, while offline or without sufficient permissions. It permanently deletes an entry only when both the move to the bin and the latest file status change are at least seven days old. This includes entries already in the bin when you enable cleanup. Click again to disable it. The setting is stored locally for each Herdr machine and download directory. Closing the pane stops its checks.
- If an operation is interrupted, pause related writes and inspect both the original paths and the hidden recycle directory. Keep both copies until you verify the files. Maintain separate backups of important data.

## Privacy and removal

- Only use trusted Herdr machines and SSH accounts. The Mod runs Python code. The write controls apply to this panel and do not restrict users who already have remote execution privileges.
- Task names appear in the panel. Submitted URLs may appear in process arguments on the host. Avoid URLs containing sensitive credentials and check filenames and terminal content before sharing screenshots.
- To uninstall, close the pane and move the Mod directory and client configuration out of the Herdr directory. To roll back, restore your backup. You can move the host configuration separately without changing the aria2 service or its queue.

## Tests

On a Linux test host with Python 3.10 or later and `aria2c`, run `python3 test.py`. It uses a temporary directory, a temporary token and an isolated aria2 process to test read-only access, batch additions, retries, magnets, torrents, pause and resume, record cleanup and download path checks.

Run `python3 test_bin.py` on the same host to test recycle bin permissions, restore conflicts, confirmation checks, symbolic links and expiry safeguards in a temporary directory. On the desktop, run `python check.py` to check the component trees. Verify layout and keyboard input separately in a running pane.

[MIT License](LICENSE)
