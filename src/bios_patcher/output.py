"""Create local review outputs without following links or replacing existing files."""

import errno
import ntpath
import os
import secrets
import stat
import sys
from contextlib import ExitStack, contextmanager
from pathlib import Path, PureWindowsPath


def _reparse(info):
    return bool(getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def _reserved_name(name):
    if hasattr(ntpath, "isreserved"):
        return ntpath.isreserved(name)
    return PureWindowsPath(name).is_reserved()


def regular_input(path):
    path = Path(path)
    if os.name == "nt" and (path.drive.startswith("\\\\") or
                            any(":" in p or _reserved_name(p)
                                for p in path.parts if p != path.anchor)):
        raise ValueError("Input must be a regular local file")
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or _reparse(info):
        raise ValueError("Input must be a regular file without a reparse point")
    return path


@contextmanager
def open_regular_input(path):
    path = regular_input(path)
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NONBLOCK", 0)
    with os.fdopen(os.open(path, flags | getattr(os, "O_NOFOLLOW", 0)), "rb") as stream:
        actual = os.fstat(stream.fileno())
        observed = path.lstat()
        if (not stat.S_ISREG(actual.st_mode) or _reparse(observed)
                or not os.path.samestat(actual, observed)):
            raise ValueError("Input changed while opening it")
        yield stream


def _hold_windows_directory(path, stack):
    # Deny delete sharing until the last child operation has finished. A
    # concurrent process cannot replace this directory with a junction.
    import ctypes
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    create = kernel.CreateFileW
    create.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                       wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)
    create.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    read_attributes, share_read_write, open_existing = 0x80, 0x3, 3
    backup_semantics, open_reparse_point = 0x02000000, 0x00200000
    handle = create(str(path), read_attributes, share_read_write, None, open_existing,
                    backup_semantics | open_reparse_point, None)
    if handle == wintypes.HANDLE(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    stack.callback(kernel.CloseHandle, handle)
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or _reparse(info):
        raise ValueError("Output directories cannot traverse links or reparse points")


def _safe_component(name):
    if (not name or name in (".", "..") or name[-1] in ". " or
            any(ord(c) < 32 or c in '<>:"/\\|?*' for c in name) or
            _reserved_name(name)):
        raise ValueError("Invalid output path component")
    return name


def local_output_path(root, requested):
    """Use only the checkout's output tree or its designated temporary tree."""
    root = Path(root).resolve(strict=True)
    path = Path(requested)
    if os.name == "nt" and (path.drive.startswith("\\\\") or bool(path.drive) != bool(path.root)):
        raise ValueError("Use a local, unambiguous output path")
    if ".." in path.parts:
        raise ValueError("Parent traversal in an output path is refused")
    path = path.absolute()
    if not (path.is_relative_to(root / "out") or
            path.is_relative_to(root / ".tmp-codex" / "tmp")):
        raise ValueError("Use an output directory under the checkout's out/ or .tmp-codex/tmp/")
    for name in path.relative_to(root).parts:
        _safe_component(name)
    return path


@contextmanager
def output_directory(root, requested):
    """Pin every ancestor. POSIX operations use the directory descriptors."""
    root = Path(root).resolve(strict=True)
    path = local_output_path(root, requested)
    with ExitStack() as stack:
        current = root
        parent_fd = None
        root_device = None
        for part in (None, *path.relative_to(root).parts):
            if part is not None:
                current = current / part
                try:
                    os.mkdir(current if os.name == "nt" else part, 0o700, dir_fd=parent_fd)
                except FileExistsError:
                    pass
            if os.name == "nt":
                _hold_windows_directory(current, stack)
            else:
                parent_fd = os.open(part or current, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                                    dir_fd=parent_fd)
                stack.callback(os.close, parent_fd)
                device = os.fstat(parent_fd).st_dev
                if part is None:
                    root_device = device
                elif device != root_device:
                    raise ValueError("Output directories must remain on the checkout's filesystem")
        yield OutputDirectory(path, parent_fd)


class OutputDirectory:
    def __init__(self, path, fd):
        self.path = path
        self.fd = fd

    def _entry(self, name):
        name = _safe_component(name)
        return self.path / name if self.fd is None else name

    def _stat(self, name):
        return os.stat(self._entry(name), dir_fd=self.fd, follow_symlinks=False)

    def exists(self, name):
        try:
            self._stat(name)
            return True
        except FileNotFoundError:
            return False

    def make_directory(self, name):
        os.mkdir(self._entry(name), 0o700, dir_fd=self.fd)
        return self._stat(name)

    @contextmanager
    def child(self, name, expected=None):
        """Open an existing child directory without creating it or following a link."""
        entry = self._entry(name)
        path = self.path / name
        with ExitStack() as stack:
            if self.fd is None:
                _hold_windows_directory(path, stack)
                fd = None
                info = self._stat(name)
            else:
                fd = os.open(entry, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=self.fd)
                stack.callback(os.close, fd)
                info = os.fstat(fd)
                if info.st_dev != os.fstat(self.fd).st_dev:
                    raise ValueError("Output directories must remain on the checkout's filesystem")
            if expected is not None and not os.path.samestat(info, expected):
                raise ValueError("Staging directory changed while opening it")
            yield OutputDirectory(path, fd)

    def regular_exists(self, name):
        try:
            info = self._stat(name)
        except FileNotFoundError:
            return False
        if not stat.S_ISREG(info.st_mode) or _reparse(info):
            raise ValueError("An existing output is not a regular file")
        return True

    def names(self):
        return os.listdir(self.path if self.fd is None else self.fd)

    def open_read(self, name):
        if not self.regular_exists(name):
            raise FileNotFoundError("Expected output file is missing")
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
        fd = os.open(self._entry(name), flags | getattr(os, "O_BINARY", 0), dir_fd=self.fd)
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or not os.path.samestat(info, self._stat(name)):
                raise ValueError("Output file changed while opening it")
            return os.fdopen(fd, "rb")
        except BaseException:
            os.close(fd)
            raise

    def discard_if_same(self, name, info):
        try:
            if os.path.samestat(self._stat(name), info):
                remove = os.rmdir if stat.S_ISDIR(info.st_mode) else os.unlink
                remove(self._entry(name), dir_fd=self.fd)
        except FileNotFoundError:
            pass

    def _discard_created(self, entries):
        for name, (info, children) in entries.items():
            try:
                if not os.path.samestat(self._stat(name), info):
                    continue
                if children is not None:
                    with self.child(name, info) as directory:
                        directory._discard_created(children)
                self.discard_if_same(name, info)
            except FileNotFoundError:
                pass
            except OSError as error:
                # Leave any entry another writer added to the private tree intact.
                if error.errno not in (errno.ENOTEMPTY, errno.EEXIST):
                    raise

    @contextmanager
    def temporary_tree(self):
        """Register each created entry so an interrupted build discards only its own files."""
        name = ".bios-pair-" + secrets.token_hex(16) + ".part"
        info = self.make_directory(name)
        children = {}
        try:
            yield name, info, children
        finally:
            self._discard_created({name: (info, children)})

    def publish_directory(self, tmp_name, info, name):
        """Atomically install a complete sibling tree without replacing even an empty directory."""
        if not os.path.samestat(self._stat(tmp_name), info):
            raise ValueError("Staging directory changed before publication")
        source, target = self._entry(tmp_name), self._entry(name)
        if os.name == "nt":
            os.rename(source, target)
            return
        # POSIX rename can replace an existing empty directory. Use the kernel's
        # exclusive operation or refuse on a filesystem without that operation.
        import ctypes

        libc = ctypes.CDLL(None, use_errno=True)
        if sys.platform.startswith("linux") and hasattr(libc, "renameat2"):
            rename, exclusive = libc.renameat2, 1  # RENAME_NOREPLACE
        elif sys.platform == "darwin" and hasattr(libc, "renameatx_np"):
            rename, exclusive = libc.renameatx_np, 4  # RENAME_EXCL
        else:
            raise OSError("Atomic no-replace directory publication is unavailable on this platform")
        rename.argtypes = (ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint)
        rename.restype = ctypes.c_int
        if rename(self.fd, os.fsencode(source), self.fd, os.fsencode(target), exclusive):
            code = ctypes.get_errno()
            if code in (errno.EEXIST, errno.ENOTEMPTY):
                raise FileExistsError(code, os.strerror(code), name)
            raise OSError(code, os.strerror(code), name)

    @contextmanager
    def temporary(self):
        name = ".bios-" + secrets.token_hex(16) + ".part"
        flags = os.O_CREAT | os.O_EXCL | os.O_RDWR | getattr(os, "O_BINARY", 0)
        fd = os.open(self._entry(name), flags, 0o600, dir_fd=self.fd)
        info = os.fstat(fd)
        try:
            with os.fdopen(fd, "w+b") as stream:
                yield name, stream
        finally:
            self.discard_if_same(name, info)

    def publish(self, tmp_name, stream, name):
        """Expose a complete file in one no-replace operation on the same volume."""
        stream.flush()
        os.fsync(stream.fileno())
        info = os.fstat(stream.fileno())
        stream.close()
        if not os.path.samestat(info, self._stat(tmp_name)):
            raise ValueError("Temporary file changed before publication")
        source, target = self._entry(tmp_name), self._entry(name)
        if os.name == "nt":
            os.rename(source, target)  # Windows rename refuses an existing name.
        else:
            os.link(source, target, src_dir_fd=self.fd, dst_dir_fd=self.fd, follow_symlinks=False)
        return info

    @contextmanager
    def staging_lock(self):
        """Serialize board selection and publication, including across CLI processes."""
        if os.name == "nt":
            # The kernel removes this exclusive reservation even if the process exits.
            flags = os.O_CREAT | os.O_EXCL | os.O_RDWR | os.O_TEMPORARY
            try:
                fd = os.open(self._entry(".flashback-stage.lock"), flags, 0o600)
            except FileExistsError as error:
                raise ValueError("Another staging operation owns this directory") from error
            try:
                yield
            finally:
                os.close(fd)
        else:
            import fcntl

            fcntl.flock(self.fd, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(self.fd, fcntl.LOCK_UN)
