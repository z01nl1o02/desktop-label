#!/usr/bin/env bash
# 桌面标签 安装/卸载脚本（uv 独立 Python 环境 + PyQt5，不依赖系统 python）
#   ./install.sh             安装
#   ./install.sh --uninstall 卸载（含独立环境）
set -e
SRC_DIR="$(cd "$(dirname "$0")" && pwd)"
APP_DIR="$HOME/.local/share/desktop_label"
VENV="$APP_DIR/venv"
APP_ENTRIES="$HOME/.local/share/applications"
DESKTOP_DIR="$(xdg-user-dir DESKTOP 2>/dev/null || echo "$HOME/Desktop")"
ENTRY_NAME="桌面标签.desktop"

export UV_PYTHON_INSTALL_DIR="${UV_PYTHON_INSTALL_DIR:-$HOME/.local/share/uv/python}"
PATH="$HOME/.local/bin:$PATH"

if [ "$1" = "--uninstall" ]; then
    for p in $(pgrep -f "desktop_label/desktop_label.py"); do
        [ "$p" != "$$" ] && kill -TERM "$p" 2>/dev/null || true
    done
    sleep 1
    rm -rf "$APP_DIR"
    rm -f "$APP_ENTRIES/$ENTRY_NAME" "$DESKTOP_DIR/$ENTRY_NAME"
    update-desktop-database "$APP_ENTRIES" 2>/dev/null || true
    echo "已卸载桌面标签（独立环境一并移除）。"
    exit 0
fi

command -v uv >/dev/null 2>&1 || {
    echo "未找到 uv，正在安装到 ~/.local/bin ..."
    curl -LsSf https://astral.sh/uv/install.sh | sh
}

# 1) 独立 Python 环境（只用 uv 管理版 CPython，避免目标机上的
#    anaconda / 系统 Python 3.12 被 uv 优先选中而劫持 venv）
mkdir -p "$APP_DIR"
if [ ! -x "$VENV/bin/python" ]; then
    echo "创建独立 Python 环境（uv，首次约 2-3 分钟，需联网）..."
    uv python install 3.12
    uv venv "$VENV" --python-preference only-managed --python 3.12 \
        || { echo "错误：venv 创建失败"; exit 1; }
    echo "安装 PyQt5 ..."
    uv pip install --python "$VENV/bin/python" PyQt5 \
        || { echo "错误：PyQt5 安装失败，请检查网络后重试"; exit 1; }
fi

# 2) 程序本体（shebang 按本机实际路径改写）+ 图标
cp "$SRC_DIR/desktop_label.py" "$APP_DIR/"
sed -i "1c#!$VENV/bin/python" "$APP_DIR/desktop_label.py"
chmod +x "$APP_DIR/desktop_label.py"
( python3 "$SRC_DIR/make_icon.py" "$APP_DIR/icon.png" \
   || "$VENV/bin/python" "$SRC_DIR/make_icon.py" "$APP_DIR/icon.png" ) \
   && echo "图标生成 OK" || echo "警告：图标生成失败，跳过（不影响功能）"

# 2.5) 输入法桥接：PyQt5 wheel 不带 fcitx 插件，从系统 fcitx-frontend-qt5 桥接
#      （Qt 5.15.x 补丁版本间二进制兼容；ibus 用户无需此步，wheel 已自带）
SYS_PLUGIN=$(find /usr/lib /usr/lib64 /usr/lib32 \
    -name libfcitxplatforminputcontextplugin.so 2>/dev/null | head -1)
DEST_PLUGIN=$("$VENV/bin/python" -c "import PyQt5, os; print(os.path.join(
    os.path.dirname(PyQt5.__file__), 'Qt5', 'plugins', 'platforminputcontexts'))")
if [ -n "$SYS_PLUGIN" ]; then
    cp -f "$SYS_PLUGIN" "$DEST_PLUGIN/" && echo "已桥接 fcitx 输入法插件。"
else
    echo "警告：未找到系统 fcitx Qt 插件，fcitx 中文输入可能不可用。"
    echo "      可执行: sudo apt install fcitx-frontend-qt5 后重新运行本脚本"
fi

# 2.6) Wayland 会话提示（本程序按 X11 设计）
if [ "$XDG_SESSION_TYPE" = "wayland" ]; then
    echo "提示：当前是 Wayland 会话，置顶/定位可能受限，建议使用 X11 会话。"
fi

# 3) .desktop 启动项
DESKTOP_FILE="$APP_DIR/desktop_label.desktop"
cat > "$DESKTOP_FILE" <<EOF
[Desktop Entry]
Type=Application
Name=桌面标签
Name[en]=Desktop Label
Comment=常驻桌面顶层的便签纸：置顶、可拖动、自动保存
Exec=$VENV/bin/python $APP_DIR/desktop_label.py
Icon=$APP_DIR/icon.png
Terminal=false
Categories=Utility;Office;
StartupWMClass=DesktopLabel
EOF

# 4) 注册到应用菜单（GNOME “活动”里可搜索）
mkdir -p "$APP_ENTRIES"
cp "$DESKTOP_FILE" "$APP_ENTRIES/$ENTRY_NAME"
update-desktop-database "$APP_ENTRIES" 2>/dev/null || true

# 5) 桌面快捷方式（双击启动）
if [ -d "$DESKTOP_DIR" ]; then
    cp "$DESKTOP_FILE" "$DESKTOP_DIR/$ENTRY_NAME"
    chmod +x "$DESKTOP_DIR/$ENTRY_NAME"
    gio set "$DESKTOP_DIR/$ENTRY_NAME" metadata::trusted true 2>/dev/null || true
fi

echo "安装完成："
echo "  环境   $VENV (uv 独立 CPython + PyQt5)"
echo "  程序   $APP_DIR/desktop_label.py"
echo "  菜单项 $APP_ENTRIES/$ENTRY_NAME"
[ -d "$DESKTOP_DIR" ] && echo "  桌面   $DESKTOP_DIR/$ENTRY_NAME"
echo "提示：桌面上首次双击若提示“是否允许启动”，选择“允许”即可。"
