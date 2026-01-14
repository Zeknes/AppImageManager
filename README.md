# AppImage Manager (aim)

**aim** is a lightweight, command-line AppImage manager for Linux. It simplifies the process of installing, updating, and managing AppImages, providing a seamless experience similar to a package manager.

**aim** 是一个轻量级的 Linux 命令行 AppImage 管理器。它简化了 AppImage 的安装、更新和管理过程，提供类似包管理器的无缝体验。

## Features / 特性

*   **User-Space Installation / 用户空间安装**: Installs to `~/Applications` and links to `~/.local/bin`. No `sudo` required. (安装到 `~/Applications` 并链接到 `~/.local/bin`，无需 `sudo` 权限。)
*   **Smart Backup / 智能备份**: Automatically backs up the previous version when updating. (更新时自动备份旧版本。)
*   **Desktop Integration / 桌面集成**: Extracts icons and `.desktop` files so apps appear in your system menu. (提取图标和 `.desktop` 文件，使应用出现在系统菜单中。)
*   **Argument Baking / 参数固化**: Bake arguments (e.g., `--ozone-platform=wayland`) directly into the executable wrapper. (将启动参数直接“烘焙”到可执行包装脚本中。)
*   **Incremental Updates / 增量更新**: Supports `zsync` for bandwidth-efficient updates. (支持 `zsync` 进行节省带宽的增量更新。)
*   **AppImageHub Search / AppImageHub 搜索**: Search and install apps directly from the AppImageHub feed. (直接从 AppImageHub 源搜索并安装应用。)

## Installation / 安装

Download the latest binary from the [Releases](https://github.com/Zeknes/AppImageManager/releases) page and place it in your PATH (e.g., `~/.local/bin`).

从 [Releases](https://github.com/Zeknes/AppImageManager/releases) 页面下载最新的二进制文件，并将其放置在您的 PATH 中（例如 `~/.local/bin`）。

```bash
# Example / 示例
chmod +x aim
mv aim ~/.local/bin/
```

## Usage / 用法

### Install / 安装

Install from a local file, a URL, or search AppImageHub.
从本地文件、URL 安装，或搜索 AppImageHub。

```bash
# Install from URL / 从 URL 安装
aim install https://example.com/app.AppImage

# Install from local file / 从本地文件安装
aim install ./app.AppImage

# Search and install / 搜索并安装
aim install obsidian

# Install with arguments (e.g., for Wayland) / 带参数安装（例如用于 Wayland）
aim install obsidian --args "--ozone-platform=wayland"
```

### Search / 搜索

Search for applications on AppImageHub.
在 AppImageHub 上搜索应用。

```bash
aim search obsidian
```

### List / 列表

List installed AppImages.
列出已安装的 AppImage。

```bash
aim list
```

### Remove / 移除

Remove an installed AppImage.
移除已安装的 AppImage。

```bash
aim remove obsidian
```

### Update / 更新

If the source URL ends with `.zsync`, `aim` will attempt an incremental update.
如果源 URL 以 `.zsync` 结尾，`aim` 将尝试增量更新。

```bash
aim install https://example.com/app.AppImage.zsync
```

### Clean / 清理

Remove old backups from `~/Applications/backups`.
清除 `~/Applications/backups` 中的旧备份。

```bash
aim clean
```

## Build from Source / 源码构建

Requirements: Python 3.10+, Conda (optional but recommended).
要求：Python 3.10+，Conda（可选但推荐）。

```bash
# Create environment / 创建环境
conda env create -f environment.yml
conda activate aim_env

# Build / 构建
./build.sh
```

The output binary will be in `dist/aim`.
输出的二进制文件位于 `dist/aim`。

## License / 许可证

MIT