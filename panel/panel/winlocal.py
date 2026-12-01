"""The two things `sessions.py` needs from Windows: reading a file somebody else is
writing, and knowing which process is a VS Code tab.

Kept apart from sessions.py so that everything there stays pure and testable: the tests
hand it a fake process table and ordinary files, and never come here.
"""
import ctypes as C
import os

WINDOWS = os.name == "nt"

#: Executables a Claude Code tab can be a child of, and the one that means "started by
#: another Claude Code process", i.e. a headless `claude -p`.
EDITORS = ("code.exe", "code - insiders.exe")
HARNESS = "claude.exe"

#: Parents walked before giving up. A tab is two steps from its editor; this is a bound
#: against a cycle in a table that changes while it is read, not a tuned number.
MAX_DEPTH = 16

if WINDOWS:
    import ctypes.wintypes as W
    import msvcrt

    _k32 = C.WinDLL("kernel32", use_last_error=True)

    class _PROCESSENTRY32W(C.Structure):
        _fields_ = [("dwSize", W.DWORD), ("cntUsage", W.DWORD),
                    ("th32ProcessID", W.DWORD),
                    ("th32DefaultHeapID", C.POINTER(C.c_ulong)),
                    ("th32ModuleID", W.DWORD), ("cntThreads", W.DWORD),
                    ("th32ParentProcessID", W.DWORD), ("pcPriClassBase", C.c_long),
                    ("dwFlags", W.DWORD), ("szExeFile", W.WCHAR * 260)]

    _k32.CreateFileW.restype = W.HANDLE
    _k32.CreateFileW.argtypes = [W.LPCWSTR, W.DWORD, W.DWORD, C.c_void_p, W.DWORD,
                                 W.DWORD, W.HANDLE]
    _k32.CreateToolhelp32Snapshot.restype = W.HANDLE
    _k32.CreateToolhelp32Snapshot.argtypes = [W.DWORD, W.DWORD]
    _k32.Process32FirstW.argtypes = [W.HANDLE, C.POINTER(_PROCESSENTRY32W)]
    _k32.Process32NextW.argtypes = [W.HANDLE, C.POINTER(_PROCESSENTRY32W)]
    _k32.OpenProcess.restype = W.HANDLE
    _k32.OpenProcess.argtypes = [W.DWORD, W.BOOL, W.DWORD]
    _k32.WaitForSingleObject.argtypes = [W.HANDLE, W.DWORD]
    _k32.GetProcessTimes.argtypes = [W.HANDLE] + [C.POINTER(W.FILETIME)] * 4
    _k32.CloseHandle.argtypes = [W.HANDLE]

    _INVALID = C.c_void_p(-1).value
    _GENERIC_READ = 0x80000000
    _SHARE_ALL = 0x1 | 0x2 | 0x4            # READ | WRITE | DELETE
    _OPEN_EXISTING = 3
    _SYNCHRONIZE = 0x00100000
    _QUERY_LIMITED = 0x1000
    _WAIT_TIMEOUT = 0x102
    _SNAP_PROCESS = 0x2
    _NO_SUCH_PID = 87                       # ERROR_INVALID_PARAMETER


def open_shared(path):
    """A binary read handle that stands in as few ways as one can.

    CPython's `open()` grants FILE_SHARE_READ and FILE_SHARE_WRITE but not
    FILE_SHARE_DELETE, so while it is held nobody can remove the file: the probe's `drop`
    fails on a block, the harness on its own session record. Those are live files of
    somebody else's program, and this is a decoration reading them.

    Measured on Windows 10 (19045), with the file held open:

        removing it, renaming it away    open(): refused        this: works
        writing into it                  open(): works          this: works
        os.replace OVER it               open(): refused        this: REFUSED as well

    The last row has no cure on the reading side, so the rest of it is discipline: open,
    read, close (`read_shared`), and nothing is opened that did not change since
    (`sessions.Registry`, `sessions.AgentReader._read_meta`).

    Raises OSError (FileNotFoundError, PermissionError) like `open()` does.
    """
    if not WINDOWS:
        return open(path, "rb")
    h = _k32.CreateFileW(path, _GENERIC_READ, _SHARE_ALL, None, _OPEN_EXISTING, 0, None)
    if h == _INVALID or h is None:
        raise C.WinError(C.get_last_error())
    try:
        fd = msvcrt.open_osfhandle(h, os.O_RDONLY | os.O_BINARY)
    except Exception:
        _k32.CloseHandle(h)
        raise
    return os.fdopen(fd, "rb")


def read_shared(path, start=0, size=-1):
    """Open, read, close. No handle outlives a call — see `open_shared`."""
    with open_shared(path) as f:
        if start:
            f.seek(start)
        return f.read(size)


class Processes:
    """The live process table, as far as a session record needs it.

    `refresh()` once per scan; `alive()` asks the kernel each time, because it is the
    answer that changes; `is_tab()` is remembered per (pid, start), because it cannot.

    FORBIDDEN here and anywhere near it: `os.kill(pid, 0)`. On Windows it maps to
    TerminateProcess, and these are somebody's working sessions.
    """

    available = WINDOWS

    def __init__(self):
        self._table = None
        self._tab = {}

    def refresh(self, wanted):
        """Forget what is not in `wanted` (pairs of pid and start) and let the table be
        taken again, if anything asks for it."""
        wanted = set(wanted)
        for key in [k for k in self._tab if k not in wanted]:
            del self._tab[key]
        self._table = None

    def alive(self, pid, started):
        """Whether `pid` runs and is the process the record is about; None when the
        kernel would not say.

        An OpenProcess that succeeds proves neither: it succeeds on an ended process for
        as long as anyone holds a handle to it, and on an unrelated one that got the
        number next. `started` is the record's `procStart`, the creation FILETIME as
        decimal text — measured equal to GetProcessTimes to the unit, on 10 records.
        """
        created, running = self._times(pid)
        if running is None:
            # A record left behind by a kill names a number that may by now be a process
            # we may not open, for good. Only one called like a tab can be the tab.
            table = self._processes()
            if not table or table.get(pid, (None, ""))[1].lower() == HARNESS:
                return None
            return False
        return running and created is not None and str(created) == str(started)

    def is_tab(self, pid, started):
        """Whether the nearest ancestor that is an editor or a Claude Code process is an
        editor; None when that could not be told.

        A tab: claude.exe <- Code.exe <- Code.exe. A headless child: claude.exe <- (the
        hook's python) <- claude.exe, and usually with the python already gone, so the
        chain just ends — which is a no as well. Every parent must be OLDER than its
        child: a parent pid is a bare number, and a number taken over by a later process
        would otherwise adopt a stranger's child.
        """
        key = (pid, str(started))
        hit = self._tab.get(key)
        if hit is None:
            hit = self._walk(pid)
            if hit is None:
                return None             # could not be told: asked again next time
            self._tab[key] = hit
        return hit

    def _walk(self, pid):
        """True, False, or None when a question on the way went unanswered."""
        table = self._processes()
        born, _ = self._times(pid)
        if born is None or not table:
            return None
        for _ in range(MAX_DEPTH):
            parent = table.get(pid, (None, ""))[0]
            if not parent or parent not in table:
                return False
            parent_born, _ = self._times(parent)
            if parent_born is None:
                return None
            if parent_born > born:
                return False
            exe = table[parent][1].lower()
            if exe == HARNESS:
                return False
            if exe in EDITORS:
                return True
            pid, born = parent, parent_born
        return False

    def _processes(self):
        if self._table is None:
            self._table = self._snapshot()
        return self._table

    @staticmethod
    def _snapshot():
        out = {}
        if not WINDOWS:
            return out
        snap = _k32.CreateToolhelp32Snapshot(_SNAP_PROCESS, 0)
        if snap == _INVALID or snap is None:
            return out
        try:
            entry = _PROCESSENTRY32W()
            entry.dwSize = C.sizeof(entry)
            ok = _k32.Process32FirstW(snap, C.byref(entry))
            while ok:
                out[entry.th32ProcessID] = (entry.th32ParentProcessID, entry.szExeFile)
                ok = _k32.Process32NextW(snap, C.byref(entry))
        finally:
            _k32.CloseHandle(snap)
        return out

    @staticmethod
    def _times(pid):
        """(creation FILETIME or None, whether it still runs or None if unanswered)."""
        if not WINDOWS:
            return None, False
        h = _k32.OpenProcess(_SYNCHRONIZE | _QUERY_LIMITED, False, pid)
        if not h:
            return None, False if C.get_last_error() == _NO_SUCH_PID else None
        try:
            t = [W.FILETIME() for _ in range(4)]
            if not _k32.GetProcessTimes(h, *[C.byref(x) for x in t]):
                return None, None
            created = (t[0].dwHighDateTime << 32) | t[0].dwLowDateTime
            return created, _k32.WaitForSingleObject(h, 0) == _WAIT_TIMEOUT
        finally:
            _k32.CloseHandle(h)
