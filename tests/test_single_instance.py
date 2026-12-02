from __future__ import annotations

import errno
import socket
import subprocess
import sys
import time
from pathlib import Path
from unittest.mock import Mock, call
from uuid import uuid4

import pytest
from PySide6.QtCore import QDir
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtTest import QSignalSpy

from tapflow.single_instance import SingleInstanceGuard


def _run_secondary_process(app, name: str) -> int:
    proc = subprocess.Popen(
        [sys.executable, "-c", """
import sys
from PySide6.QtCore import QCoreApplication
from tapflow.single_instance import SingleInstanceGuard
app = QCoreApplication([])
guard = SingleInstanceGuard(sys.argv[1])
try:
    sys.exit(int(guard.acquire()))
finally:
    guard.close()
""", name],
        cwd=Path(__file__).resolve().parents[1],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    deadline = time.monotonic() + 10.0
    while proc.poll() is None:
        app.processEvents()
        if time.monotonic() > deadline:
            proc.kill()
            raise TimeoutError("secondary instance probe timed out")
        time.sleep(0.01)
    app.processEvents()
    stdout, stderr = proc.communicate()
    assert proc.returncode == 0, f"secondary failed ({proc.returncode}): {stdout}{stderr}"
    return proc.returncode


def test_named_instance_activation_cleanup_and_stale_socket(app):
    name = "tapflow-test-" + uuid4().hex[:12]
    if sys.platform != "win32":
        # A crashed Unix listener leaves its directory entry behind.
        path = Path(QDir.tempPath()) / name
        with socket.socket(socket.AF_UNIX) as stale:
            try:
                stale.bind(str(path))
            except PermissionError as exc:
                if exc.errno == errno.EPERM:
                    pytest.skip("sandbox denies bind() for named Unix sockets")
                raise
    first, second = SingleInstanceGuard(name), SingleInstanceGuard(name)
    woke = QSignalSpy(first.activated)
    try:
        assert first.acquire() and first.acquire()
        # A second process must finish sending SHOW before its Qt objects are destroyed.
        _run_secondary_process(app, name)
        assert woke.count() or woke.wait(2000)
        _run_secondary_process(app, name)
        assert woke.count() == 2 or woke.wait(2000)
        first.close()
        first.close()
        if sys.platform != "win32":
            assert not path.exists()
        assert second.acquire()
        woke_second = QSignalSpy(second.activated)
        _run_secondary_process(app, name)
        assert woke_second.count() or woke_second.wait(2000)
    finally:
        second.close()
        first.close()
        QLocalServer.removeServer(name)


@pytest.mark.skipif(sys.platform == "win32", reason="QLocalSocket uses named pipes on Windows")
def test_activation_over_connected_unix_sockets(app, monkeypatch):
    # Supply connected descriptors to exercise the real Qt stream even when bind() is unavailable.
    name = "tapflow-test-" + uuid4().hex[:12]
    first, second = SingleInstanceGuard(name), SingleInstanceGuard(name)
    pending = []
    monkeypatch.setattr(first._server, "hasPendingConnections", lambda: bool(pending))
    monkeypatch.setattr(first._server, "nextPendingConnection", pending.pop)

    def connect(client, address):
        assert address == name
        left, right = socket.socketpair()
        peer = QLocalSocket(first._server)
        assert peer.setSocketDescriptor(left.detach())
        assert client.setSocketDescriptor(right.detach())
        pending.append(peer)
        first._server.newConnection.emit()

    monkeypatch.setattr(QLocalSocket, "connectToServer", connect)
    woke = QSignalSpy(first.activated)
    try:
        assert not second.acquire()
        second.close()
        assert woke.count() or woke.wait(1000)
        assert woke.count() == 1
        client = QLocalSocket()
        client.connectToServer(name)
        client.write(b"SH")
        assert client.waitForBytesWritten(1000)
        app.processEvents()
        assert woke.count() == 1
        client.write(b"OW\n")
        assert client.waitForBytesWritten(1000)
        assert woke.count() == 2 or woke.wait(1000)
        other = QLocalSocket()
        other.connectToServer(name)
        other.write(b"NOPE\n")
        assert other.waitForBytesWritten(1000)
        app.processEvents()
        assert woke.count() == 2
    finally:
        second.close()
        first.close()
        first.close()


def test_guard_removes_stale_endpoint_before_listen_and_can_retry(app, monkeypatch):
    name = "tapflow-test-" + uuid4().hex[:12]
    guard = SingleInstanceGuard(name)
    operations = Mock()
    monkeypatch.setattr(guard, "_notify_owner", lambda: False)
    monkeypatch.setattr(QLocalServer, "removeServer", operations.remove)
    monkeypatch.setattr(guard._server, "listen", operations.listen)
    operations.listen.side_effect = [False, True]
    with pytest.raises(OSError):
        guard.acquire()
    assert guard.acquire()
    guard.close()
    assert operations.mock_calls == [call.remove(name), call.listen(name)] * 2


def test_secondary_app_exits_before_creating_backends_or_window(app, monkeypatch):
    from tapflow import app as desktop

    monkeypatch.setattr(SingleInstanceGuard, "acquire", lambda self: False)
    monkeypatch.setattr(desktop, "native_backends", lambda: pytest.fail("created secondary backends"))
    assert desktop.main([]) == 0
