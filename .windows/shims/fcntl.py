"""Windows stand-in for the one fcntl call workspace/worker.py makes: an exclusive,
non-blocking lock on data/worker.lock so only one worker runs. Only on the worker's
PYTHONPATH when started through .windows/dev.mjs; the app's own code is unchanged."""
import msvcrt

LOCK_EX = 2
LOCK_NB = 4
LOCK_UN = 8


def flock(file, operation):
    fd = file.fileno()
    if operation & LOCK_UN:
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
        return
    try:
        msvcrt.locking(fd, msvcrt.LK_NBLCK if operation & LOCK_NB else msvcrt.LK_LOCK, 1)
    except OSError as exc:
        raise BlockingIOError(str(exc)) from exc
