# 桌面标签 (Desktop Label)

常驻桌面**顶层**的无边框便签纸。基于 **uv 部署的独立 CPython 3.12 + PyQt5**，
完全不依赖系统/Anaconda 的 Python 环境。

> 为何不用 Tkinter：本机可用的所有 Tk 构建（Anaconda Tk8.6、python-build-standalone
> Tk9.0）均未编译 Xft，只能用 X 核心位图字体，中文出现豆腐块。PyQt5 自带完整字体栈
> （freetype/fontconfig/抗锯齿），中文渲染、输入法、复制粘贴全部原生可靠。

## 安装 / 卸载

```bash
./install.sh              # 安装：独立环境 + 程序 + 应用菜单 + 桌面快捷方式
./install.sh --uninstall  # 卸载（独立环境一并移除）
```

安装后：
- **GNOME 活动/应用列表** 搜索“桌面标签”点击启动；
- 桌面 **桌面标签** 快捷方式，双击启动（首次需“允许启动”）。

## 使用

| 操作 | 方式 |
|---|---|
| 输入文字 | 点击纸面直接输入，**fcitx 中文输入法可用**（qt 插件已从系统桥接；ibus 用户由 Qt 自带插件支持） |
| 移动便签 | 拖动顶部窄条，或 **Alt + 左键** 在纸面任意处拖动 |
| 调整大小 | 拖动右下角缩放把手 |
| 复制/粘贴 | Ctrl+C / Ctrl+V，或右键菜单 → 编辑；中键粘贴 X11 PRIMARY 选区 |
| 浏览全部记录 | 内容溢出一屏时右侧**自动出现滚动条**（无需时不占空间） |
| 背景颜色 / 透明度 / 字号 | 右键菜单调节（含自定义颜色） |
| 置顶开关 | 左上角 ▲（橙色=置顶中）/ △，或右键菜单；由窗口管理器原生保证 |
| 退出 | 右上角 ×（或 Ctrl+Q），退出前自动保存 |

## 自动保存

- 停止输入 ~1.2s 自动写盘；移动/缩放后 0.8s 保存；切出窗口立即保存；退出时保存。
- 内容、窗口位置/大小、背景色、透明度、字号全部持久化于
  `~/.config/desktop_label/note.json`
- 异常退出最多丢失最近约 1 秒输入；SIGTERM/SIGINT 也会优雅保存后退出。

## 其他

```bash
desktop_label.py --reset   # 忽略已保存内容，恢复默认便签
```

- 单实例保护（flock）：重复启动弹提示。
- 透明度经 Qt `setWindowOpacity` → X11 `_NET_WM_WINDOW_OPACITY`，已实测生效。
- 置顶经 Qt `WindowStaysOnTopHint` → `_NET_WM_STATE_ABOVE`，GNOME(X11) 下生效。
- 需要 X11 会话（GNOME Wayland 下行为可能受限）。
- 中文输入：依赖会话变量 `QT_IM_MODULE=fcitx`（会话已设好）；更换输入法框架后重跑
  install.sh 会自动桥接对应 Qt 插件（fcitx 插件取自系统 fcitx-frontend-qt5 包）。
- 资源占用：常驻内存约 85MB（Qt 完整图形栈），空闲 CPU ≈ 0%（事件驱动，
  仅有 1.5s 心跳空定时器用于信号处理）。

## 文件结构

```
desktop_label.py   主程序（PyQt5 单文件）
make_icon.py       生成便签纸应用图标
install.sh         安装/卸载（uv 引导、独立环境、快捷方式）
~/.local/share/desktop_label/     安装位置（venv 独立环境）
~/.config/desktop_label/          配置与锁文件
```
