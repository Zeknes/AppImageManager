import argparse
import os
import sys
import shutil
import time
import requests
import subprocess
from pathlib import Path
import tempfile
from rich.console import Console
from rich.table import Table
from rich.prompt import Confirm
from rich.progress import Progress
import json

# Constants
APPIMAGEHUB_FEED = "https://appimage.github.io/feed.json"
INSTALL_DIR = Path.home() / "Applications"
BIN_DIR = Path.home() / ".local/bin"
BACKUP_DIR = INSTALL_DIR / "backups"
DB_FILE = INSTALL_DIR / "installed.json"  # Simple tracking of installed apps
APPLICATIONS_DIR = Path.home() / ".local/share/applications"
ICONS_DIR = Path.home() / ".local/share/icons/hicolor/256x256/apps" # Standard icon path

console = Console()

def ensure_dirs():
    """Ensure necessary directories exist."""
    try:
        if not INSTALL_DIR.exists():
            INSTALL_DIR.mkdir(parents=True, exist_ok=True)
        if not BACKUP_DIR.exists():
            BACKUP_DIR.mkdir(parents=True, exist_ok=True)
        if not BIN_DIR.exists():
            BIN_DIR.mkdir(parents=True, exist_ok=True)
        if not APPLICATIONS_DIR.exists():
            APPLICATIONS_DIR.mkdir(parents=True, exist_ok=True)
        if not ICONS_DIR.exists():
            ICONS_DIR.mkdir(parents=True, exist_ok=True)
    except Exception as e:
        console.print(f"[red]Error creating directories: {e}[/red]")
        sys.exit(1)

def get_filename_from_url(url):
    """Extract filename from URL."""
    if "content-disposition" in url:
        # This is a simplification; a real implementation might need a HEAD request
        pass
    return url.split("/")[-1]

def download_to_temp(url):
    """Download file to a temporary file."""
    try:
        response = requests.get(url, stream=True)
        response.raise_for_status()
        total_size = int(response.headers.get('content-length', 0))
        
        fd, temp_path = tempfile.mkstemp()
        os.close(fd)
        temp_path = Path(temp_path)

        with Progress() as progress:
            task = progress.add_task(f"[cyan]Downloading...", total=total_size)
            with open(temp_path, 'wb') as f:
                for chunk in response.iter_content(chunk_size=8192):
                    f.write(chunk)
                    progress.update(task, advance=len(chunk))
        return temp_path
    except Exception as e:
        console.print(f"[red]Error downloading file: {e}[/red]")
        return None

def update_via_zsync(url, target_path):
    """Update using zsync if available."""
    zsync_path = shutil.which("zsync")
    if not zsync_path:
        return False
    
    # zsync requires a .zsync file URL.
    # Usually AppImages have a corresponding .zsync file.
    # Or the update information is embedded in the AppImage.
    # But here we are installing/updating from a URL.
    # If the URL ends with .zsync, we can use it.
    # If not, we can try appending .zsync?
    
    # Actually, standard AppImage update uses the embedded update information.
    # But for initial install or simple update from URL, zsync is tricky unless we have the .zsync URL.
    
    # If the user provides a .zsync URL, we use it.
    if not url.endswith(".zsync"):
        # Try to guess? Or just skip zsync for now unless explicit.
        # Many GitHub releases provide .zsync files.
        return False

    console.print(f"[cyan]Using zsync to update from {url}...[/cyan]")
    temp_target = target_path.with_suffix(".part")
    try:
        # zsync -o target_path url
        # We need to download to a temp file first to be safe?
        # zsync handles partial downloads.
        
        # If target exists, zsync uses it as seed.
        # We should copy target to temp, run zsync on temp, then move back.
        
        if target_path.exists():
            shutil.copy2(target_path, temp_target)
            
        cmd = [zsync_path, "-o", str(temp_target), url]
        subprocess.run(cmd, check=True)
        
        if temp_target.exists():
            shutil.move(str(temp_target), str(target_path))
            return True
    except Exception as e:
        console.print(f"[yellow]zsync failed: {e}. Falling back to full download.[/yellow]")
        if temp_target.exists():
            temp_target.unlink()
            
    return False

def search_appimagehub(query):
    """Search AppImageHub."""
    try:
        console.print("[cyan]Fetching AppImageHub feed...[/cyan]")
        response = requests.get(APPIMAGEHUB_FEED)
        response.raise_for_status()
        data = response.json()
        
        items = data.get("items", [])
        results = []
        
        query = query.lower()
        for item in items:
            name = item.get("name", "").lower()
            desc = item.get("description", "").lower()
            if query in name or query in desc:
                results.append(item)
        
        return results
    except Exception as e:
        console.print(f"[red]Error searching AppImageHub: {e}[/red]")
        return []

def make_executable(path):
    """Make file executable."""
    mode = os.stat(path).st_mode
    os.chmod(path, mode | 0o111)

def extract_integration_files(appimage_path, app_name):
    """Extract icon and .desktop file from AppImage."""
    icon_path = None
    desktop_content = None
    temp_dir = None
    
    try:
        temp_dir = Path(tempfile.mkdtemp(prefix="aim_extract_"))
        
        # 1. Extract .DirIcon
        cmd = [str(appimage_path), "--appimage-extract", ".DirIcon"]
        subprocess.run(cmd, cwd=temp_dir, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
        
        extracted_icon = temp_dir / "squashfs-root" / ".DirIcon"
        
        # Handle symlinked icon
        if extracted_icon.is_symlink():
            real_icon_name = os.readlink(extracted_icon)
            cmd = [str(appimage_path), "--appimage-extract", real_icon_name]
            subprocess.run(cmd, cwd=temp_dir, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
            extracted_icon = temp_dir / "squashfs-root" / real_icon_name

        if extracted_icon.exists():
            ext = extracted_icon.suffix or ".png"
            target_icon = ICONS_DIR / f"{app_name}{ext}"
            shutil.copy2(extracted_icon, target_icon)
            icon_path = str(target_icon)

        # 2. Extract .desktop file
        # Try to extract *.desktop using shell expansion inside the runtime? Unlikely.
        # Let's blindly try to extract a few patterns.
        candidates = [f"{app_name}.desktop", "default.desktop", f"{appimage_path.stem}.desktop"]
        
        # Let's try to run the AppImage with --appimage-extract *.desktop
        cmd = [str(appimage_path), "--appimage-extract", "*.desktop"]
        subprocess.run(cmd, cwd=temp_dir, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
        
        # Check if any desktop file was extracted
        squashfs_root = temp_dir / "squashfs-root"
        desktop_files = list(squashfs_root.glob("*.desktop"))
        
        if desktop_files:
            # Use the first one found
            with open(desktop_files[0], "r") as f:
                desktop_content = f.read()
        
        shutil.rmtree(temp_dir)
    except Exception as e:
        # console.print(f"[yellow]Warning during extraction: {e}[/yellow]")
        if temp_dir and temp_dir.exists():
            shutil.rmtree(temp_dir)
            
    return icon_path, desktop_content

def create_desktop_entry(name, exec_path, icon_path=None, original_content=None):
    """Create a .desktop file."""
    desktop_file = APPLICATIONS_DIR / f"{name}.desktop"
    
    if original_content:
        # Modify the Exec and Icon lines
        lines = original_content.splitlines()
        new_lines = []
        for line in lines:
            if line.startswith("Exec="):
                # Keep arguments if any? Usually AppImage desktop files have Exec=AppRun %F
                # We want Exec=wrapper_path %F
                # Check if there are args in original Exec
                parts = line.split("=", 1)[1].strip().split(" ", 1)
                args = parts[1] if len(parts) > 1 else ""
                new_lines.append(f"Exec={exec_path} {args}")
            elif line.startswith("Icon=") and icon_path:
                # Icon name should be the one we installed (without extension usually, or full path)
                # We installed it as {name}.{ext} in hicolor
                # So Icon={name} should work
                new_lines.append(f"Icon={name}")
            elif line.startswith("TryExec="):
                continue # Remove TryExec as it might point to internal path
            else:
                new_lines.append(line)
        content = "\n".join(new_lines) + "\n"
    else:
        content = f"""[Desktop Entry]
Type=Application
Name={name.capitalize()}
Exec={exec_path}
Terminal=false
Categories=Utility;
"""
        if icon_path:
            content += f"Icon={name}\n"
    
    try:
        with open(desktop_file, "w") as f:
            f.write(content)
        console.print(f"[green]Created desktop entry: {desktop_file}[/green]")
    except Exception as e:
        console.print(f"[red]Error creating desktop entry: {e}[/red]")

def remove_desktop_entry(name):
    """Remove .desktop file and icon."""
    # Check both system and local
    paths = [
        APPLICATIONS_DIR / f"{name}.desktop",
        Path.home() / ".local/share/applications" / f"{name}.desktop"
    ]
    
    for p in paths:
        if p.exists():
            try:
                p.unlink()
                console.print(f"[green]Removed desktop entry: {p}[/green]")
            except Exception as e:
                console.print(f"[red]Error removing desktop entry {p}: {e}[/red]")

    # Remove icon (simple check)
    for ext in [".png", ".svg", ".xpm", ""]:
        icon_path = ICONS_DIR / f"{name}{ext}"
        if icon_path.exists():
            try:
                icon_path.unlink()
            except:
                pass

def get_target_from_wrapper(path):
    """Check if a file is a wrapper script and return the target AppImage path."""
    try:
        if not path.is_file() or path.is_symlink():
            return None
        
        with open(path, "r", errors="ignore") as f:
            first_line = f.readline()
            if not first_line.startswith("#!/bin/bash"):
                return None
            
            # Read a few lines to find exec
            for _ in range(5):
                line = f.readline()
                if not line:
                    break
                if line.strip().startswith("exec \""):
                    # exec "/opt/AppImages/Target.AppImage" ...
                    parts = line.split('"')
                    if len(parts) >= 2:
                        target_path = Path(parts[1])
                        if str(target_path).startswith(str(INSTALL_DIR)):
                            return target_path
    except Exception:
        pass
    return None

def cmd_install(args):
    """Handle install command."""
    ensure_dirs()
    source = args.source
    
    # Determine source type and filename
    if source.startswith("http://") or source.startswith("https://"):
        filename = get_filename_from_url(source)
        is_url = True
    elif Path(source).exists():
        source_path = Path(source)
        filename = source_path.name
        is_url = False
    else:
        # Try to search AppImageHub
        console.print(f"[cyan]'{source}' is not a file or URL. Searching AppImageHub...[/cyan]")
        results = search_appimagehub(source)
        if not results:
            console.print(f"[red]No results found for '{source}'.[/red]")
            sys.exit(1)
        
        # If multiple results, ask user? Or pick first?
        # For now, list them and ask user to pick if multiple, or just pick first if 1.
        if len(results) > 1:
            table = Table(title="Search Results")
            table.add_column("Index")
            table.add_column("Name")
            table.add_column("Description")
            for i, res in enumerate(results):
                table.add_row(str(i+1), res.get("name"), res.get("description", "")[:50]+"...")
            console.print(table)
            
            choice = console.input("Enter index to install (0 to cancel): ")
            try:
                idx = int(choice) - 1
                if idx < 0 or idx >= len(results):
                    console.print("Cancelled.")
                    return
                selected = results[idx]
            except:
                return
        else:
            selected = results[0]
            console.print(f"Found: [bold]{selected.get('name')}[/bold]")

        # Get download link
        links = selected.get("links", [])
        download_url = None
        for link in links:
            if link.get("type") == "Download":
                download_url = link.get("url")
                break
        # Fallback to GitHub
        if not download_url:
             for link in links:
                if link.get("type") == "GitHub":
                    # This is usually the repo URL. We need to find the release.
                    # This is hard without GitHub API.
                    # For now, just warn.
                    console.print(f"[yellow]No direct download link found. Please visit: {link.get('url')}[/yellow]")
                    return

        if not download_url:
            console.print("[red]No download URL found.[/red]")
            return
            
        source = download_url
        filename = get_filename_from_url(source)
        # If filename is generic (e.g. "download"), try to guess from name
        if not filename.endswith(".AppImage") and not filename.endswith(".appimage"):
             filename = f"{selected.get('name')}.AppImage"
             
        is_url = True

    target_path = INSTALL_DIR / filename

    # Determine link name early to check for existing version via symlink
    link_name = filename.lower().replace(".appimage", "")
    if "-" in link_name:
        parts = link_name.split("-")
        if len(parts[0]) > 2:
            link_name = parts[0]

    # Check for existing version via symlink or wrapper (Smart Backup)
    wrapper_path = BIN_DIR / link_name
    existing_target = None

    if wrapper_path.is_symlink():
        try:
            existing_target = wrapper_path.resolve()
        except:
            pass
    elif wrapper_path.exists():
        existing_target = get_target_from_wrapper(wrapper_path)

    if existing_target and str(existing_target).startswith(str(INSTALL_DIR)) and existing_target.exists() and existing_target != target_path:
        console.print(f"[yellow]Found existing version '{existing_target.name}' via '{link_name}'. Backing up...[/yellow]")
        timestamp = int(time.time())
        backup_name = f"{existing_target.name}.{timestamp}.bak"
        backup_path = BACKUP_DIR / backup_name
        try:
            shutil.move(str(existing_target), str(backup_path))
            console.print(f"[green]Backed up old version to {backup_path}[/green]")
        except Exception as e:
            console.print(f"[red]Error backing up old version: {e}[/red]")
    
    # Handle existing file (Backup) - if exact filename exists (e.g. re-installing same version)
    if target_path.exists():
        console.print(f"[yellow]File '{filename}' already exists. Backing up...[/yellow]")
        timestamp = int(time.time())
        backup_name = f"{filename}.{timestamp}.bak"
        backup_path = BACKUP_DIR / backup_name
        try:
            shutil.move(str(target_path), str(backup_path))
            console.print(f"[green]Backed up to {backup_path}[/green]")
        except Exception as e:
            console.print(f"[red]Error backing up file: {e}[/red]")
            sys.exit(1)

    # Install (Download or Copy)
    if is_url:
        # Try zsync if available and applicable
        # Note: We need a .zsync URL for zsync.
        # If source is .AppImage, we might check if .zsync exists?
        # For now, only use zsync if source ends with .zsync
        if source.endswith(".zsync"):
             # Target path should be the AppImage, not .zsync
             # But we don't know the AppImage name from .zsync url easily without parsing
             # Assuming target_path is set correctly above (stripping .zsync?)
             # Actually get_filename_from_url would return .zsync
             if target_path.suffix == ".zsync":
                 target_path = target_path.with_suffix("") # Remove .zsync extension
             
             if update_via_zsync(source, target_path):
                 console.print(f"[green]Updated {target_path.name} via zsync[/green]")
             else:
                 sys.exit(1)
        else:
            temp_file = download_to_temp(source)
            if not temp_file:
                sys.exit(1)
            shutil.move(str(temp_file), str(target_path))
    else:
        try:
            shutil.copy2(source, target_path)
        except Exception as e:
            console.print(f"[red]Error copying file: {e}[/red]")
            sys.exit(1)

    make_executable(target_path)
    console.print(f"[green]Installed {filename} to {INSTALL_DIR}[/green]")

    # Create Wrapper Script (instead of Symlink)
    # link_name was determined earlier
    wrapper_path = BIN_DIR / link_name
    
    extra_args = args.args if args.args else ""
    
    try:
        if wrapper_path.exists() or wrapper_path.is_symlink():
             # Check if it's our wrapper or a symlink
             # If it's a symlink, remove it (we are upgrading to wrapper)
             if wrapper_path.is_symlink():
                 console.print(f"[yellow]Replacing symlink {link_name} with wrapper script...[/yellow]")
                 wrapper_path.unlink()
             elif wrapper_path.exists():
                 console.print(f"[yellow]Overwriting existing {link_name}...[/yellow]")
                 wrapper_path.unlink()

        # Create wrapper script
        with open(wrapper_path, "w") as f:
            f.write("#!/bin/bash\n")
            f.write(f'exec "{target_path}" {extra_args} "$@"\n')
        
        make_executable(wrapper_path)
        console.print(f"[green]Created wrapper script: {link_name} -> {target_path}[/green]")
        if extra_args:
            console.print(f"[cyan]Baked in arguments: {extra_args}[/cyan]")

    except Exception as e:
        console.print(f"[red]Error creating wrapper script: {e}[/red]")
        console.print(f"[yellow]You might need to add {INSTALL_DIR} to your PATH manually.[/yellow]")

    # Desktop Integration
    icon_path, desktop_content = extract_integration_files(target_path, link_name)
    create_desktop_entry(link_name, str(wrapper_path), icon_path, desktop_content)

def cmd_list(args):
    """List installed AppImages."""
    ensure_dirs()
    table = Table(title="Installed AppImages")
    table.add_column("Command", style="cyan")
    table.add_column("Filename", style="magenta")
    table.add_column("Size", justify="right")
    
    # Scan BIN_DIR for symlinks pointing to INSTALL_DIR
    # And scan INSTALL_DIR for files
    
    installed_files = {}
    if INSTALL_DIR.exists():
        for f in INSTALL_DIR.glob("*"):
            if f.is_file():
                installed_files[str(f)] = {"filename": f.name, "size": f"{f.stat().st_size / (1024*1024):.2f} MB", "command": "-"}

    if BIN_DIR.exists():
        for f in BIN_DIR.glob("*"):
            target = None
            if f.is_symlink():
                try:
                    target = f.resolve()
                except (OSError, ValueError):
                    continue
            else:
                target = get_target_from_wrapper(f)
            
            if target and str(target).startswith(str(INSTALL_DIR)) and str(target) in installed_files:
                installed_files[str(target)]["command"] = f.name

    for path, info in installed_files.items():
        table.add_row(info["command"], info["filename"], info["size"])

    console.print(table)

def cmd_remove(args):
    """Remove an AppImage."""
    ensure_dirs()
    target_name = args.name
    
    # Check if it's a command name or filename
    target_file = None
    symlink_to_remove = None
    
    # Check in BIN_DIR first (command name)
    possible_wrapper = BIN_DIR / target_name
    if possible_wrapper.exists():
        if possible_wrapper.is_symlink():
            try:
                resolved = possible_wrapper.resolve()
                if str(resolved).startswith(str(INSTALL_DIR)):
                    target_file = resolved
                    symlink_to_remove = possible_wrapper
            except:
                pass
        else:
            target = get_target_from_wrapper(possible_wrapper)
            if target:
                target_file = target
                symlink_to_remove = possible_wrapper

    # If not found via wrapper/symlink, check INSTALL_DIR (filename)
    if not target_file:
        possible_file = INSTALL_DIR / target_name
        if possible_file.exists():
            target_file = possible_file
            # Try to find reverse wrapper/symlink
            for f in BIN_DIR.glob("*"):
                if f.is_symlink():
                    if f.resolve() == target_file:
                        symlink_to_remove = f
                        break
                else:
                    target = get_target_from_wrapper(f)
                    if target == target_file:
                        symlink_to_remove = f
                        break
    
    if not target_file:
        console.print(f"[red]Error: AppImage '{target_name}' not found.[/red]")
        sys.exit(1)
        
    console.print(f"Found: [bold]{target_file.name}[/bold]")
    if symlink_to_remove:
        console.print(f"Symlink: [bold]{symlink_to_remove}[/bold]")
        
    if not args.yes:
        if not Confirm.ask("Are you sure you want to remove this?"):
            return

    try:
        if symlink_to_remove:
            symlink_to_remove.unlink()
            console.print(f"[green]Removed wrapper/symlink {symlink_to_remove}[/green]")
        
        target_file.unlink()
        console.print(f"[green]Removed file {target_file}[/green]")
        
        # Remove desktop entry
        # We need the command name. If we found a symlink, use its name.
        # If not, we might guess from filename?
        if symlink_to_remove:
            remove_desktop_entry(symlink_to_remove.name)
        else:
            # Try to guess
            name = target_file.name.lower().replace(".appimage", "")
            if "-" in name:
                parts = name.split("-")
                if len(parts[0]) > 2:
                    name = parts[0]
            remove_desktop_entry(name)

    except Exception as e:
        console.print(f"[red]Error removing: {e}[/red]")

def cmd_show(args):
    """Show details of an installed AppImage."""
    ensure_dirs()
    target_name = args.name
    
    # Logic similar to remove to find the file
    target_file = None
    symlink_name = "-"
    
    possible_wrapper = BIN_DIR / target_name
    if possible_wrapper.exists():
        if possible_wrapper.is_symlink():
            try:
                resolved = possible_wrapper.resolve()
                if str(resolved).startswith(str(INSTALL_DIR)):
                    target_file = resolved
                    symlink_name = possible_wrapper.name
            except:
                pass
        else:
            target = get_target_from_wrapper(possible_wrapper)
            if target:
                target_file = target
                symlink_name = possible_wrapper.name

    if not target_file:
        possible_file = INSTALL_DIR / target_name
        if possible_file.exists():
            target_file = possible_file
            for f in BIN_DIR.glob("*"):
                if f.is_symlink():
                    if f.resolve() == target_file:
                        symlink_name = f.name
                        break
                else:
                    target = get_target_from_wrapper(f)
                    if target == target_file:
                        symlink_name = f.name
                        break
    
    if not target_file:
        console.print(f"[red]Error: AppImage '{target_name}' not found.[/red]")
        sys.exit(1)

    stat = target_file.stat()
    table = Table(title=f"Details: {target_name}")
    table.add_column("Property", style="cyan")
    table.add_column("Value", style="white")
    
    table.add_row("Filename", target_file.name)
    table.add_row("Path", str(target_file))
    table.add_row("Command", symlink_name)
    table.add_row("Size", f"{stat.st_size / (1024*1024):.2f} MB")
    table.add_row("Created", time.ctime(stat.st_ctime))
    table.add_row("Modified", time.ctime(stat.st_mtime))
    
    console.print(table)

def cmd_search(args):
    """Search AppImageHub."""
    results = search_appimagehub(args.query)
    if not results:
        console.print("No results found.")
        return
        
    table = Table(title=f"Search Results: {args.query}")
    table.add_column("Name", style="cyan")
    table.add_column("Description")
    
    for res in results:
        table.add_row(res.get("name"), res.get("description", "")[:60]+"...")
        
    console.print(table)

def cmd_clean(args):
    """Clean old backups."""
    ensure_dirs()
    if not BACKUP_DIR.exists():
        console.print("No backups directory found.")
        return

    backups = list(BACKUP_DIR.glob("*"))
    if not backups:
        console.print("No backups found.")
        return

    console.print(f"Found {len(backups)} backup files.")
    if not args.yes:
        if not Confirm.ask("Delete all backups?"):
            return

    for backup in backups:
        try:
            if backup.is_file():
                backup.unlink()
                console.print(f"[green]Deleted {backup.name}[/green]")
        except Exception as e:
            console.print(f"[red]Error deleting {backup.name}: {e}[/red]")

def main():
    parser = argparse.ArgumentParser(description="AppImage Manager (aim)")
    subparsers = parser.add_subparsers(dest="command", help="Command to run")

    # Install
    parser_install = subparsers.add_parser("install", aliases=["in"], help="Install an AppImage")
    parser_install.add_argument("source", help="File path or URL")
    parser_install.add_argument("--args", help="Extra arguments to bake into the executable (e.g. --ozone-platform=wayland)")
    parser_install.set_defaults(func=cmd_install)

    # List
    parser_list = subparsers.add_parser("list", help="List installed AppImages")
    parser_list.set_defaults(func=cmd_list)

    # Remove
    parser_remove = subparsers.add_parser("remove", aliases=["rm", "uninstall"], help="Remove an AppImage")
    parser_remove.add_argument("name", help="Name or command of the AppImage")
    parser_remove.add_argument("-y", "--yes", action="store_true", help="Skip confirmation")
    parser_remove.set_defaults(func=cmd_remove)

    # Show
    parser_show = subparsers.add_parser("show", help="Show details of an AppImage")
    parser_show.add_argument("name", help="Name or command of the AppImage")
    parser_show.set_defaults(func=cmd_show)

    # Search
    parser_search = subparsers.add_parser("search", help="Search AppImageHub")
    parser_search.add_argument("query", help="Search query")
    parser_search.set_defaults(func=lambda args: cmd_search(args))

    # Clean
    parser_clean = subparsers.add_parser("clean", help="Clean backups")
    parser_clean.add_argument("-y", "--yes", action="store_true", help="Skip confirmation")
    parser_clean.set_defaults(func=cmd_clean)

    args = parser.parse_args()
    
    if hasattr(args, "func"):
        args.func(args)
    else:
        parser.print_help()

if __name__ == "__main__":
    main()