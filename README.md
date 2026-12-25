# Dekisugi for SteamOS & Bazzite Linux

[![CI Hygiene & Automated Tests](https://github.com/cyuumi/dekisugi/actions/workflows/ci.yml/badge.svg)](https://github.com/cyuumi/dekisugi/actions/workflows/ci.yml)

专为 **Steam Deck**、**Bazzite** 及现代 Linux 桌面打造的高性能代理管理与网络加速工具。完美支持原生桌面模式与全屏 GameMode（掌机游戏模式）。

> **双端同构生态**：Windows 原生 C# + Linux/SteamOS Gamescope 原生 GTK3 双端零依赖绿色轻量方案。如果你同时使用 Windows PC，请访问姐妹项目 [`cyuumi/dekisugiwin`](https://github.com/cyuumi/dekisugiwin)。

---

## 📦 下载安装与首次启动（Installation & Quick Start）

1. **下载并解压发行包**：从 Releases 下载 Linux 压缩包（推荐 `.tar.gz` 以完整保留可执行权限），解压到任意固定目录（例如 `~/Applications/dekisugi` 或 `~/Downloads/dekisugi`）。
2. **启动方式（重要）**：
   - 在 **KDE Dolphin** 等文件管理器中，请直接双击解压目录内的 **`Dekisugi.desktop`**（名称显示为 `Dekisugi (Start)`），或在终端运行 `./Start_Dekisugi.sh`。
   - **不要直接双击 `dekisugi.py`**：Dolphin 默认会用文本编辑器打开 `.py` 源码文件，而不是执行程序。`Start_Dekisugi.sh` 会在启动前自动检查并补齐 `bin/mihomo` 的可执行权限。
3. **首次启动自动完成的配置**：
   - **应用菜单与桌面图标**：程序会自动写入应用菜单（`~/.local/share/applications/Dekisugi.desktop`），并在首次启动时**一次性**创建桌面快捷方式（如之后你手动删除桌面图标，程序会尊重选择，不会再次强行创建）。
   - **自动入库 Steam GameMode**：首次在桌面模式运行且检测到本地 Steam 账户时，程序会自动将 `Dekisugi` 注册为非 Steam 游戏并生成 4 件套封面；如果你在 Steam 库里手动移除，之后可在桌面面板左侧底部按钮随时手动重新添加。
4. **移动程序文件夹后的自愈**：
   - 请保留目录内的便携启动器 **`Dekisugi.desktop`** 与 **`Start_Dekisugi.sh`** 同目录，不要把便携启动器单独拖出到桌面。
   - 如果后续把整个 `dekisugi` 文件夹移动到了新位置，只需进入新文件夹双击一次里面的 **`Dekisugi.desktop`**（或运行 `./Start_Dekisugi.sh`），程序会自动将应用菜单、已保留的桌面快捷方式、开机自启项以及（Steam 未运行时的）GameMode 快捷方式路径更新到新目录。
5. **关于 SteamOS 免密码说明**：
   - **系统代理模式**、订阅更新、节点测速、开机自启与自动入库 GameMode 均**无需设置系统密码**，解压即可使用；
   - 仅当开启 **TUN 模式** 或 **禁用门户检测（Portal Bypass）** 需要一次内核/系统级授权时，才会检查系统用户密码；若检测到 SteamOS 尚未设置密码，界面会提供中英双语引导提示你先在 `Konsole` 中执行 `passwd` 设置密码（不影响先继续使用系统代理模式）。

---

## 🚀 两种运行模式详解与选型建议

Dekisugi 提供两种独立且强大的代理接管模式，用户可根据场景自由切换：

### 1. TUN 模式（虚拟网卡透明代理，⭐️ 掌机游戏模式强烈推荐）
- **实现原理**：在 Linux 内核层创建虚拟网卡设备（`Meta/tun`），在三层 IP 协议栈层面透明拦截并接管系统所有网络数据包（涵盖 TCP、UDP 与 DNS 查询）。
- **核心优势**：
  - **全协议覆盖**：不仅网页和商店走代理，Steam 原生底层登录服务器（UDP 27015~27030）、好友系统、游戏内联机对战以及游戏下载全链路接管。
  - **免应用配置**：无需各个软件单独支持代理协议，系统内任何游戏和应用透明翻墙。
  - **掌机免密提权**：底层已做 `cap_net_admin` 自动授权，无需在 GameMode 下频繁输入 sudo 密码。
- **推荐场景**：**进入 Steam 游戏模式（GameMode）前务必开启此模式**。

### 2. 系统代理模式（桌面办公与轻度加速）
- **实现原理**：向桌面网络总线注入标准 HTTP/SOCKS 代理设置（指向 `127.0.0.1:7890`），联动配置 GNOME GSettings、KDE Plasma `kioslaverc`、Flatpak 用户覆盖层及 Shell 环境变量。
- **核心优势**：
  - 轻量迅捷，完全不需要 root 权限与虚拟网卡。
  - 自动接管桌面浏览器、Electron 应用、终端工具以及 Steam 商店/社区网页。
- **推荐场景**：桌面模式下的日常办公、轻量浏览、下载测试。

---

## ⚙️ 代理生效与进程状态刷新机制（用户预期说明）

由于 Linux 操作系统内核对进程私有内存环境（`/proc/<pid>/environ`）的保护机制，应用在启停代理时的响应行为如下：

### 1. 打开系统代理时
- **可动态热刷新的应用（即时生效，无需重启）**：
  - **现代桌面浏览器**（Chrome, Edge, Firefox, Brave 等）；
  - **基于 Electron / CEF 构建的应用**（如 Antigravity, VS Code, Discord 等）；
  - **KDE 原生网络套件**（Dolphin 文件管理器, Discover 软件中心等）；
  - **Steam 网页助手**（`steamwebhelper` 会被自动刷新，商店与登录界面即时走代理）。
- **静态环境变量依赖应用（需重启或开机自启）**：
  - 在开启代理**之前就已经启动**且不监听桌面总线的第三方命令行工具或老旧原生软件；
  - **解决方法**：只需将该应用彻底关闭并重新打开一次；或者在 Dekisugi 中勾选 **开机自启**，重启系统后所有进程自启动起即处于全局代理状态。

### 2. 停止系统代理时（一键彻底拔除，100% 纯净还原）
- **触发方式**：点击桌面顶栏开关、GameMode 停止按钮，或托盘菜单点击 **“Stop Service”**（停止服务）：
  - **GSettings**：`mode 'none'` 并彻底清空主机与端口重置为系统默认；
  - **KDE kioslaverc**：`ProxyType 0` 并删除所有代理服务器键值；
  - **systemd 会话**：彻底执行 `unset-environment`，杜绝任何环境变量滞留；
  - **Flatpak & Shell**：清除持久化覆盖层与 `~/.dekisugi` 配置文件。
- **效果**：系统网络瞬间恢复 100% 纯直连。当你携带掌机切换到无需代理的 Wi-Fi（如境外网络、软路由节点）时，点击停止即可原生直连，绝不会出现端口死锁或连接被拒。

> **📌 GUI 面板与后台核心解耦说明**：
> - **启动 GUI**：仅打开管理界面，**不会自动开启代理**，保持原核心运行状态不变；代理仅在用户点击“启动”或开启“开机自启”并在系统引导时启动。
> - **退出面板（Exit Panel）**：托盘菜单点击“Exit Panel”仅退出前端界面与托盘进程以释放内存，**绝不会停止后台代理服务**；如需完全停用代理，请点击“Stop Service”或界面中的“停止”按钮。

---

## 🎮 SteamOS / Bazzite：从初装到 GameMode 完整使用流转

为了在掌机游戏模式下获得最丝滑的体验，请遵循以下推荐流程：

```
1. 桌面模式双击启动  ──>  2. 填订阅并开启核心/自启  ──>  3. 自动入库 GameMode  ──>  4. 返回游戏模式畅玩
```

### 第一步：桌面模式初装与配置
1. 切换到 SteamOS / Bazzite 的 **Desktop Mode（桌面模式）**；
2. 双击解压目录内的 **`Dekisugi.desktop`**（或运行 `./Start_Dekisugi.sh`）启动，粘贴你的订阅链接并点击保存/下载配置；
3. 打开总开关启动核心，按需开启：
   - **TUN 模式**（推荐，确保游戏模式全协议加速；首次在桌面模式开启会弹出一次性管理员授权框）；
   - **开机自启**（确保掌机开机或重启后 `dekisugi-core.service` 自动常驻）；
4. 程序首次在桌面模式运行会自动将 **Dekisugi** 注册为 Steam 非游戏应用并生成 4 件套封面；如未自动添加或曾手动移除，可点击面板左侧底部 **“游戏模式 / Steam”** 按钮随时一键补齐。

### 第二步：返回游戏模式（GameMode）
1. 双击桌面上的 **“Return to Gaming Mode（返回游戏模式）”**；
2. 此时系统后台的 `dekisugi-core.service` 守护进程保持活跃运行，TUN 模式已在内核层接管流量；
3. Steam 登录界面、QR 码登录、好友列表与云存档即可直接秒连登录。

### 第三步：在游戏模式中随时唤出控制面板
- 进入 GameMode 后，打开 Steam 游戏库 -> **“非 Steam”** 分类，找到并启动 **Dekisugi**；
- Dekisugi 拥有专为掌机手柄设计的全屏黑色沉浸式操作界面，支持使用手柄方向键与 A/B 键进行：
  - 核心启停与 TUN 切换；
  - 节点一键延迟测速与切换；
  - 增强模式 / 原生模式无缝切换。

---

## ✨ 核心进阶能力（Advanced Capabilities）

- **无损分层覆写引擎**：所有个人定制保存在 `config/overrides/`（`ports.yaml`、`dns.yaml`、`sniffer.yaml`、`hosts.yaml`、`rules.yaml`、`nodes.yaml`），与订阅基底合并生成 `config/runtime.yaml`，更新订阅或升级面板绝不覆盖个人配置，并自动兼容迁移旧版单文件 `override.yaml`。
- **进阶设置视图（AdvancedView）**：支持自定义 `mixed-port` / `redir-port` / `tproxy-port`、`external-controller` / `secret`（含显隐开关）、2×2 分块覆写面板、原生模式安全锁与一键网络修复；存在自定义节点时主面板同步展示计数胶囊。
- **Morandi YAML / URI 编辑器**：内置轻量语法高亮编辑器（`MorandiCodeEditor`），支持 `dns` / `sniffer` / `hosts` / `rules` / 单节点校验保存，以及 6×5 地区国旗选择器（`FlagPickerPopover`）。
- **12 协议解析与 3 态 `Chain-Relay` 链式代理**：支持常见代理 URI、住宅代理简写及容错 YAML 导入；每个自定义节点支持 `直连` / `链式出口（RELAY_EXIT）` / `链式入口（RELAY_ENTRY）` 三态角色并自动组装 `Chain-Relay` 代理组（内部元数据绝不泄露到 `runtime.yaml`）。
- **29 国离线 Cairo 国旗矢量渲染**：内置 29 个国家/地区国旗与地球直连图标的本地矢量绘制，离线优先、零远程抓图，无网络环境下同样清晰锐利。
- **SHA-256 Fail-Closed 自更新与轻量 `_panel.tar.gz` 更新**：支持 TLS 1.2+、多路线故障切换与低速自动切线、取消下载、ELF 校验、`.new`/`.old` 原子替换回滚与写排除保护（严格保护 `config.yaml`、`settings.json` 与 `overrides/`）。

---

## 🛠 常用命令与故障排查

- **查看后台核心服务状态**：
  ```bash
  systemctl --user status dekisugi-core
  ```
- **查看内核实时运行日志**：
  ```bash
  journalctl --user -u dekisugi-core -f
  ```
- **手动彻底复位系统网络直连**：
  ```bash
  python3 dekisugi.py --stop
  ```
- **运行零依赖自动化测试套件**：
  ```bash
  python3 -m unittest discover -s tests -v
  ```
