from __future__ import annotations

import sys
from hashlib import sha256

from PySide6.QtCore import QDir, QLockFile, QObject, Signal, Slot
from PySide6.QtNetwork import QLocalServer, QLocalSocket


DEFAULT_SERVER_NAME = "tapflow-clicker-v1"
_SHOW = b"SHOW\n"
_TIMEOUT_MS = 2500


def _allow_windows_activation(peer: QLocalSocket) -> None:
    # The newly launched process can pass its foreground permission to the
    # owner of this named pipe before requesting that its window be activated.
    try:
        import ctypes
        from ctypes import wintypes

        get_owner = ctypes.WinDLL("kernel32").GetNamedPipeServerProcessId
        get_owner.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.ULONG)]
        get_owner.restype = wintypes.BOOL
        pid = wintypes.ULONG()
        if get_owner(int(peer.socketDescriptor()), ctypes.byref(pid)):
            allow = ctypes.WinDLL("user32").AllowSetForegroundWindow
            allow.argtypes = [wintypes.DWORD]
            allow.restype = wintypes.BOOL
            allow(pid.value)
    except Exception:
        pass


class SingleInstanceGuard(QObject):
    activated = Signal()

    def __init__(self, server_name: str = DEFAULT_SERVER_NAME):
        super().__init__()
        self.server_name = server_name
        self._server = QLocalServer(self)
        self._server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        self._server.newConnection.connect(self._accept)
        digest = sha256(server_name.encode("utf-8")).hexdigest()
        self._lock_path = QDir.temp().filePath(f"tapflow-{digest}.lock")

    def acquire(self) -> bool:
        """Return True for the owner, False after notifying it. Raise on IPC failure."""
        if self._server.isListening():
            return True
        # Serialize probe, stale endpoint removal and listen across concurrent launches.
        lock = QLockFile(self._lock_path)
        if not lock.tryLock(3 * _TIMEOUT_MS):
            raise OSError(f"无法获取单实例启动锁：{lock.error().name}")
        try:
            if self._notify_owner():
                return False
            QLocalServer.removeServer(self.server_name)
            if not self._server.listen(self.server_name):
                raise OSError(self._server.errorString())
            return True
        finally:
            lock.unlock()

    def _notify_owner(self) -> bool:
        peer = QLocalSocket()
        try:
            peer.connectToServer(self.server_name)
            if not peer.waitForConnected(_TIMEOUT_MS):
                errors = QLocalSocket.LocalSocketError
                if peer.error() in (errors.ServerNotFoundError, errors.ConnectionRefusedError):
                    return False
                raise OSError(peer.errorString())
            if sys.platform == "win32":
                _allow_windows_activation(peer)
            if peer.write(_SHOW) != len(_SHOW):
                raise OSError(peer.errorString())
            peer.flush()
            while peer.bytesToWrite():
                if not peer.waitForBytesWritten(_TIMEOUT_MS):
                    if peer.bytesToWrite() == 0:
                        break
                    raise OSError(peer.errorString())
            return True
        finally:
            peer.close()

    @Slot()
    def _accept(self) -> None:
        while self._server.hasPendingConnections():
            peer = self._server.nextPendingConnection()
            peer.setReadBufferSize(len(_SHOW))
            peer.disconnected.connect(peer.deleteLater)
            peer.readyRead.connect(self._ready_read)
            self._read_request(peer)

    @Slot()
    def _ready_read(self) -> None:
        self._read_request(self.sender())

    def _read_request(self, peer: QLocalSocket) -> None:
        if peer.canReadLine() or peer.bytesAvailable() >= len(_SHOW):
            request = bytes(peer.read(len(_SHOW)))
            peer.disconnectFromServer()
            if request == _SHOW:
                self.activated.emit()

    def close(self) -> None:
        self._server.close()
        for peer in self._server.findChildren(QLocalSocket):
            peer.abort()
            peer.deleteLater()
