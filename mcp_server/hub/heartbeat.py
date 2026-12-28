"""Keeps Python's event loop awake in sandboxes that block socket.send.

asyncio is woken from other threads by a byte sent through a local socket pair. Some sandboxes refuse that call,
asyncio ignores the error, and a server that reads its input in a thread then hangs. There, a short timer wakes it.
"""
import asyncio
import socket


def needed():
    a, b = socket.socketpair()
    with a, b:
        try:
            a.send(b"x")
            return False
        except OSError:
            return True


def start():
    """Call inside a running loop. The timer is no task, so it also runs while the loop shuts down, and ends with it."""
    loop = asyncio.get_running_loop()

    def beat():
        loop.call_later(0.05, beat)

    if needed():
        beat()
