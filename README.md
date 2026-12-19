# herdr-aria2 · Violet Pulse

A keyboard-driven aria2 dashboard for Herdr App. Monitor a remote queue, paste links and manage downloads beside your terminal. The RPC token stays on the aria2 host.

Herdr App 原生分屏下载面板。紫色柱状图显示最近五分钟的速率，橙色显示上传，分段进度条显示任务进度。窗口可见时每两秒刷新一次，底部显示一次状态查询的 RPC 耗时。

## 运行截图

| 下载面板 · Downloads | 回收站 · Recycle bin |
| --- | --- |
| [![下载速率、任务分类和分段进度条](docs/dashboard.png)](docs/dashboard.png) | [![回收站条目、容量、恢复和永久删除操作](docs/bin.png)](docs/bin.png) |

以上截图由 `herdr-app shot` 在 Herdr App 中实拍，使用内置 DEMO 数据。点击图片可查看原图。

## 先试用

需要 Herdr App、可用的 `herdr-app` 命令和 Python 3.10+。界面检查使用 Herdr App 0.1.21。以下命令在仓库根目录运行，Linux 和 macOS 可将 `python` 换成 `python3`。

```sh
python install.py
python check.py
```

第一条检查组件并显示目标目录，第二条验证 18 种界面状态。Herdr 检查组件时可能在源码目录生成本机类型定义。

安装会新建 `mods/herdr-aria2`。如果目标已存在，安装器会停止。升级前先关闭旧分屏，将旧目录及客户端配置备份到 mods 之外。

```sh
python install.py --install
```

选中目标终端，在命令面板搜索 **Violet Pulse**，或执行一次以下命令。每次执行都会新增一个右侧分屏。

```sh
herdr-app do pane.split --direction right --mod herdr-aria2
```

没有客户端配置时自动进入 **DEMO**，使用内置示例数据，不会连接下载服务。添加配置后关闭并重新打开分屏。已有同名旧配置的用户应先核对字段。

## 接入现有 aria2

1. 在 Herdr 中连接运行 aria2 的 Linux 主机。用 `hc ls` 确认机器名。该主机需要 Python 3.10+，运行账户必须能读取 aria2 配置并访问本机 HTTP JSON-RPC 服务。
2. 在这台主机上，按 [host.example.json](examples/host.example.json) 创建 `~/.config/herdr-aria2/host.json`。将 `aria2Config` 指向已有且包含 `rpc-secret=` 设置的文件，填写实际端口。容器用户请填写宿主机可读的配置路径和映射端口。桥接程序只访问主机的 `127.0.0.1`。无需将 RPC 暴露到公网。
3. 在桌面端，按 [client.example.json](examples/client.example.json) 创建 `~/.config/herdr-app/herdr-aria2.json`。如果设置了 `HERDR_APP_HOME`，请放在该目录下。`machine` 填 Herdr 机器名。客户端配置不要写入 RPC 密钥。
4. 打开面板，检查 **READ ONLY**、任务数量和速率。确认连接的是目标服务后，按需将主机端 `allowWrites` 设为 `true`，客户端 `readOnly` 设为 `false`，两者都满足才会显示 **LIVE** 并允许操作。
5. 上传种子还需要桌面端 Python 和 OpenSSH。将 `localPython` 设为实际 Python 可执行文件，将 `sshAlias` 设为指向**同一主机和用户**的受信任 SSH 别名。先验证主机密钥与免交互登录。省略该别名可禁用上传。其他操作使用 Herdr 的远程执行通道。

## 操作

| 键 | 操作 |
| --- | --- |
| a | 打开添加面板。粘贴 HTTP(S) 或 BTIH 磁力链接，每行一条，可混合选择多个 .torrent 文件 |
| h / l | 切换 Active、Queued、Done、Failed |
| j / k | 选择任务 |
| p | 暂停或恢复 |
| d | 移除任务或记录。Keep files 保留下载文件 |
| b | 打开 Bin 回收站。按 r 刷新，Esc 或 b 返回 |
| c | 在 Done 清除当前列出的完成记录，保留文件 |
| t | 在 Failed 根据可用来源重试，保留原失败记录 |
| r / ? / Esc | 刷新、帮助、取消或返回终端 |

每次最多添加 50 个项目，单个种子上限 8 MiB。等待列表显示前 100 条，Done 和 Failed 从最近 100 条停止记录分类。重试依赖可用的原始链接、种子或信息哈希，不能恢复所有自定义请求头及过期凭据。批量操作可能部分成功，重试前请检查队列。

## 文件回收与恢复

默认关闭。只有在确认路径映射且有备份时才启用。将主机端 `rpcDirectory` 设为 aria2 看到的绝对下载目录，`downloadRoot` 设为对应的宿主机实际目录，再设置 `allowTrash` 为 `true`。原生部署通常两个目录相同。只使用专属下载目录，避免映射整个文件系统或共享资料库。

选择 **Trash files…** 并再次确认后，程序会先停止仍在运行的任务，再把符合条件的文件移到下载根目录下独立的 `.herdr-trash-*` 目录，保留相对路径。回收不会释放磁盘空间。程序会拒绝越界路径、符号链接、硬链接及检测到的共享文件。文件移动和 RPC 操作无法作为单个事务提交，出现异常时先检查队列及回收目录。

### 在 Bin 中管理文件

按 **b** 或点击顶部 **Bin**，查看各条目的回收时间、文件数和占用空间。回收站只管理本 Mod 创建的命名格式且归当前用户所有的私有目录。目录检查未通过时跳过并提示数量。实际操作要求客户端允许写入、主机端开启 `allowWrites` 和 `allowTrash`，并配置有效的 `downloadRoot`。

- **Restore…** 先列出文件供确认，再按原相对路径恢复。不会覆盖已有文件，也不会重启下载任务。恢复使用硬链接，需要同一文件系统支持硬链接。遇到重名冲突，请先处理冲突再刷新。
- **Delete…** 永久删除选定条目，**Empty bin…** 永久删除确认列表里的所有合格条目。两者均需确认，无法撤销。清空前若列表有变化，需刷新并重新确认。
- **Auto · Off** 默认关闭。手动确认开启后，面板实例运行期间每小时检查一次，跳过正在交互、离线或权限不足的情况。仅永久删除回收时间及条目中最近一次文件状态变化均已满 7 天的内容，包含开启前已有的条目。再次点击即可关闭。开关保存在本机，按 Herdr 机器和下载目录区分。关闭面板后没有后台清理服务。
- 若操作中断，请暂停相关写入，检查原路径和隐藏回收目录，保留两处文件直到核实完整性。重要文件应另有备份。

## 隐私与卸载

- 只在可信的 Herdr 主机和 SSH 账户上运行。Mod 会执行 Python 代码。读写开关控制本面板的操作，不能限制已有远程执行权限的用户。
- 任务名会显示在面板中。提交的链接可能出现在主机进程参数中，请避免带敏感凭据的链接。分享截图前检查文件名和终端内容。
- 卸载时关闭分屏，将 Mod 目录和客户端配置移出 Herdr 目录。还原旧版时恢复备份。主机端配置可独立移走，无需修改 aria2 服务或下载队列。

## 测试

在装有 Python 3.10+ 和 `aria2c` 的 Linux 测试环境运行 `python3 test.py`。测试使用临时目录、临时密钥和独立的 aria2 进程，覆盖只读权限、批量添加、重试、磁力链接、种子、暂停恢复、记录清理和回收路径检查。同一环境下运行 `python3 test_bin.py` 可在临时目录验证回收站权限、还原冲突、清空确认、符号链接和到期保护。桌面界面测试用 `python check.py`。组件树检查不能替代实际分屏的像素与键盘测试。

[MIT License](LICENSE)
