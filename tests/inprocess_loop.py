"""Optional ASGI-only loop for a Windows sandbox that disallows even socketpair().

No network access is added. Registering any file descriptor raises an error.
Normal test runs use Python's default event loop; set INVOICE_ASGI_MEMORY_LOOP=1
only in a socket-restricted environment.
"""

import asyncio
import selectors
import threading


class MemorySelector(selectors.BaseSelector):
    def __init__(self):
        self.wake = threading.Event()

    def register(self, fileobj, events, data=None):
        raise RuntimeError("The in-process ASGI test loop does not support file descriptors")

    def unregister(self, fileobj):
        raise KeyError(fileobj)

    def select(self, timeout=None):
        self.wake.wait(timeout)
        self.wake.clear()
        return []

    def get_map(self):
        return {}

    def close(self):
        self.wake.set()


class MemoryLoop(asyncio.SelectorEventLoop):
    def __init__(self):
        super().__init__(selector=MemorySelector())

    def _make_self_pipe(self):
        pass

    def _close_self_pipe(self):
        pass

    def _write_to_self(self):
        self._selector.wake.set()
