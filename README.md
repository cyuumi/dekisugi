# Dekisugi for SteamOS & Bazzite Linux

[![CI Hygiene & Automated Tests](https://github.com/cyuumi/dekisugi/actions/workflows/ci.yml/badge.svg)](https://github.com/cyuumi/dekisugi/actions/workflows/ci.yml)

面向 **Steam Deck**、**Bazzite** 及现代 Linux 桌面的轻量代理管理客户端，基于系统自带 Python3 + GTK3，同时提供桌面面板/托盘界面与 GameMode 全屏手柄界面。

> Windows 对应版本见姐妹仓库 [`cyuumi/dekisugiwin`](https://github.com/cyuumi/dekisugiwin)。

---

## 安装与首次启动

1. **下载并解压发行包**：从 Releases 下载 Linux 压缩包（推荐 `.tar.gz` 以保留可执行权限），解压到任意固定目录（例如 `~/Applications/dekisugi` 或 `~/Downloads/dekisugi`）。
2. **启动方式**：
   - 在 **KDE Dolphin** 等文件管理器中双击解压目录内的 **`Dekisugi.desktop`**（显示为 `Dekisugi (Start)`），或在终端运行 `./Start_Dekisugi.sh`。
   - **不要直接双击 `dekisugi.py`**：Dolphin 默认会用文本编辑器打开 `.py` 文件。`Start_Dekisugi.sh` 会在启动前补齐 `bin/mihomo` 的可执行权限。
3. **首次启动自动完成的配置**：
   - **应用菜单与桌面图标**：写入应用菜单（`~/.local/share/applications/Dekisugi.desktop`），并在首次启动时一次性创建桌面快捷方式；若之后手动删除桌面图标，程序不会再次创建。
   - **自动入库 Steam GameMode**：首次在桌面模式运行且检测到本地 Steam 账户时，会将 `Dekisugi` 注册为非 Steam 游戏并生成 4 件套封面；若之后在 Steam 库里移除，可通过桌面面板左下角按钮重新添加。
4. **移动程序文件夹**：
   - 请保持 **`Dekisugi.desktop`** 与 **`Start_Dekisugi.sh`** 在同一目录，不要把便携启动器单独拖出到桌面。
   - 移动整个文件夹后，在新位置双击一次 **`Dekisugi.desktop`**（或运行 `./Start_Dekisugi.sh`），程序会自动更新应用菜单、已保留的桌面快捷方式、开机自启项以及（Steam 未运行时的）GameMode 快捷方式路径。
5. **SteamOS 免密码说明**：
   - **系统代理模式**、订阅更新、节点测速、开机自启与入库 GameMode 均**无需设置系统密码**，解压即可使用。
   - 仅开启 **TUN 模式** 或 **禁用门户检测（Portal Bypass）** 需要一次系统授权时，才会检查用户密码；若未设置，界面会提示在 `Konsole` 中执行 `passwd`（不影响继续使用系统代理模式）。

---

## 运行模式说明

Dekisugi 提供两种代理接管模式，可按场景切换：

### 1. TUN 模式（GameMode 推荐）
- **实现方式**：通过 Linux 虚拟网卡（`Meta/tun`）在三层拦截 TCP、UDP 与 DNS 流量。
- **特点**：
  - 覆盖网页、商店以及 Steam 原生登录、好友、联机对战与下载流量。
  - 无需各应用单独支持代理配置。
  - 首次授权 `cap_net_admin` 后，在 GameMode 下可免密启停。
- **适用场景**：进入 Steam 游戏模式（GameMode）前建议开启。

### 2. 系统代理模式（桌面日常）
- **实现方式**：向桌面环境写入指向 `127.0.0.1:7890` 的 HTTP/SOCKS 代理（GNOME GSettings、KDE Plasma `kioslaverc`、Flatpak 用户覆盖层及 Shell 环境变量）。
- **特点**：无需 root 权限或虚拟网卡，自动接管浏览器、Electron 应用、终端工具和 Steam 商店/社区网页。
- **适用场景**：桌面模式下的日常浏览、办公和下载。

---

## 代理生效与还原说明

由于 Linux 不允许外部进程修改已运行进程的私有环境变量（`/proc/<pid>/environ`），不同应用在启停代理时的表现如下：

### 1. 开启系统代理时
- **即时生效**：Chrome / Edge / Firefox / Brave 等现代浏览器、Electron / CEF 应用、KDE 原生应用（Dolphin / Discover），以及会被自动刷新的 `steamwebhelper`。
- **需重启或开机自启生效**：在开启代理前已启动且不监听桌面代理变更的命令行工具或原生软件。重启对应应用，或在 Dekisugi 开启 **开机自启** 后重启系统即可。

### 2. 停止系统代理时
点击桌面顶栏开关、GameMode 停止按钮，或托盘菜单中的 **“Stop”** 后，程序会按顺序还原：
- **GSettings**：设回 `mode 'none'` 并重置代理主机与端口；
- **KDE `kioslaverc`**：设回 `ProxyType 0` 并移除代理键值；
- **systemd 用户会话**：执行 `unset-environment` 清理代理变量；
- **Flatpak & Shell**：清除用户覆盖层与 `~/.dekisugi`；若启动前存在外部非回环代理，则按事务备份优先还原外部代理。

> **GUI 面板与后台核心解耦说明**：
> - **启动 GUI**：只打开管理界面，不会自动启动或重启代理核心。
> - **退出面板（Exit）**：可选择仅退出前端界面（保持后台核心运行），或停止核心并还原直连后再退出。

---

## SteamOS / Bazzite 使用流程

```text
桌面模式双击启动 -> 填订阅并启动核心/自启 -> 自动入库 GameMode -> 返回游戏模式使用
```

### 第一步：桌面模式初装与配置
1. 切换到 SteamOS / Bazzite 的 **Desktop Mode（桌面模式）**。
2. 双击解压目录内的 **`Dekisugi.desktop`**（或运行 `./Start_Dekisugi.sh`），填入订阅链接并保存。
3. 开启核心服务，按需开启：
   - **TUN 模式**（首次开启会弹出一次管理员授权框）；
   - **开机自启**（让 `dekisugi-core.service` 随用户会话启动）。
4. 首次在桌面模式运行会自动将 **Dekisugi** 添加为 Steam 非游戏应用并生成 4 件套封面；如曾手动移除，可点击面板左下角 **“游戏模式 / Steam”** 按钮重新添加。

### 第二步：返回游戏模式（GameMode）
1. 双击桌面上的 **“Return to Gaming Mode（返回游戏模式）”**。
2. 后台 `dekisugi-core.service` 继续保持运行，TUN 模式下 Steam 登录、好友与云存档直接走代理。

### 第三步：在游戏模式中唤出面板
- 在 Steam 游戏库 -> **“非 Steam”** 中启动 **Dekisugi**。
- GameMode 界面针对手柄操作适配，支持方向键与 A/B/Y/LB/RB 键完成核心启停、TUN 切换、节点测速/切换以及增强/原生模式切换。

---

## 进阶能力

- **模块化无损覆写**：个人定制存放在 `config/overrides/`（`ports.yaml`、`dns.yaml`、`sniffer.yaml`、`hosts.yaml`、`rules.yaml`、`nodes.yaml`），与订阅基底合并生成 `config/runtime.yaml`，更新订阅或面板不覆盖个人配置，并自动迁移旧版单文件 `override.yaml`。
- **高级设置页（AdvancedView）**：支持自定义 `mixed-port` / `redir-port` / `tproxy-port`、`external-controller` / `secret`、2×2 分块覆写开关、原生模式锁定与一键网络修复；有自定义节点时主面板会显示计数徽标。
- **YAML / URI 编辑器**：内置轻量高亮编辑器（`MorandiCodeEditor`），支持 `dns` / `sniffer` / `hosts` / `rules` / 单节点校验保存，以及 6×5 地区旗帜选择器（`FlagPickerPopover`）。
- **12 协议解析与 `Chain-Relay` 链式代理**：支持常见代理 URI、住宅代理简写与容错 YAML 导入；节点支持 `直连` / `前置 Entry` / `落地 Exit` 三态角色并自动组装 `Chain-Relay` 组（内部元数据不会写入 `runtime.yaml`）。
- **29 国离线 Cairo 矢量旗帜**：离线绘制 29 个国家/地区旗帜与地球图标，不依赖远程图标抓取。
- **可靠性与自更新**：支持 TLS 1.2+、SHA-256 校验、多路线切换与取消下载、`.new`/`.old` 原子回滚与 `_panel.tar.gz` 轻量更新；核心/代理操作串行加锁，支持停机状态校验、休眠唤醒自愈与 `OnFailure` 代理清理兜底。

---

## 常用命令与故障排查

- **查看后台核心服务状态**：
  ```bash
  systemctl --user status dekisugi-core
  ```
- **查看实时日志**：
  ```bash
  journalctl --user -u dekisugi-core -f
  ```
- **手动停止核心并还原直连**：
  ```bash
  python3 dekisugi.py --stop
  ```
- **运行自动化测试**：
  ```bash
  python3 -m unittest discover -s tests -v
  ```
