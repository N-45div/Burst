"""Is a test that set real files aside still running? Runs ON THE KEEPER.

A process number alone is not enough: after a restart the same number can belong to another
program. So a test writes down its number and when it started, and both must still match.
"""
import os


def started(pid):
    """When this process started (clock ticks since boot, as text), or "" when it is not running or
    this is not Linux."""
    try:
        with open("/proc/%d/stat" % pid) as f:
            bits = f.read().rsplit(")", 1)[1].split()         # the name in brackets may hold spaces
            return "" if bits[0] in "ZX" else bits[19]        # Z or X: dead, only its number is left. Else field 22
    except (OSError, IndexError, ValueError):
        return ""


def running(pid, start=""):
    """True while that very process is still running."""
    if pid <= 0:
        return False
    if pid == os.getpid():
        return True
    if os.path.isdir("/proc/self"):                # Linux: the number and the start time must both match
        now = started(pid)
        return bool(now) and (not start or now == start)
    try:                                           # elsewhere: only whether the number is in use
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:
        pass
    return True
