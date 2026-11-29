"""Local MCP server (stdio). All file-system writes of the agent go through these tools.

The server is locked to one root folder, passed in the ORGANIZER_ROOT env var.
There is no delete tool and move_file never overwrites.
"""
import os
import stat

from mcp.server.fastmcp import FastMCP

ROOT = os.path.abspath(os.environ.get("ORGANIZER_ROOT", os.getcwd()))
mcp = FastMCP("file-organizer", log_level="WARNING")


def _inside_root(path: str) -> str:
    path = os.path.abspath(path)
    if os.path.normcase(os.path.commonpath([path, ROOT])) != os.path.normcase(ROOT):
        raise ValueError(f"Path is outside the root folder: {path}")
    return path


def _skip(name: str, full: str) -> bool:
    """Hidden, temporary and system files are never touched."""
    low = name.lower()
    if name.startswith((".", "~$")) or low.endswith(".tmp") or low == "desktop.ini":
        return True
    attrs = getattr(os.stat(full), "st_file_attributes", 0)
    return bool(attrs & (stat.FILE_ATTRIBUTE_HIDDEN | stat.FILE_ATTRIBUTE_SYSTEM)) if attrs else False


@mcp.tool()
def list_files(recursive: bool = False, max_files: int = 1000) -> dict:
    """List files under the root: name, ext, path, size, mtime."""
    files = []
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = [d for d in dirnames if not d.startswith(".")] if recursive else []
        for name in filenames:
            full = os.path.join(dirpath, name)
            if _skip(name, full):
                continue
            st = os.stat(full)
            files.append({"name": name, "ext": os.path.splitext(name)[1].lower().lstrip("."),
                          "path": full, "size": st.st_size, "mtime": st.st_mtime})
            if len(files) >= max_files:
                return {"files": files, "truncated": True}
    return {"files": files, "truncated": False}


@mcp.tool()
def make_dir(path: str) -> dict:
    """Create a folder (and missing parents). Returns the folders that were actually created."""
    path = _inside_root(path)
    created, p = [], path
    while not os.path.exists(p):
        created.append(p)
        p = os.path.dirname(p)
    os.makedirs(path, exist_ok=True)
    return {"created": list(reversed(created))}


@mcp.tool()
def move_file(src: str, dst: str) -> dict:
    """Move one file. Fails if the source is missing or the destination already exists."""
    src, dst = _inside_root(src), _inside_root(dst)
    if not os.path.isfile(src):
        raise FileNotFoundError(f"Source file not found: {src}")
    if os.path.exists(dst):
        raise FileExistsError(f"Destination already exists: {dst}")
    os.rename(src, dst)
    return {"moved": True}


def main() -> None:
    mcp.run()  # stdio


if __name__ == "__main__":
    main()
