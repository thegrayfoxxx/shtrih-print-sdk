"""Local, bounded request/reply channel to the x86 COM host."""

import base64
import json
import os
import subprocess
from importlib.resources import files
from pathlib import Path
from queue import Empty, Queue
from threading import Thread
from typing import Any

from .errors import DriverError, ResponseTimeoutError

# The first pipe line contains the packaged host, never caller-provided code.
# Keep it off the Windows command line, whose size is limited.
_BOOTSTRAP = (
    "$ErrorActionPreference = 'Stop'; "
    "[Console]::InputEncoding = [Text.UTF8Encoding]::new($false); "
    "[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false); "
    "$source = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String([Console]::ReadLine())); "
    ". ([ScriptBlock]::Create($source))"
)


class DriverBridge:
    def __init__(self, timeout: float) -> None:
        self._timeout = timeout
        self._process: subprocess.Popen[bytes] | None = None
        self._startup = b""

    @property
    def running(self) -> bool:
        return self._process is not None and self._process.poll() is None

    def start(self) -> None:
        if os.name != "nt":
            raise DriverError("AddIn.DrvLP requires Windows")
        system_root = os.environ.get("SystemRoot")
        if not system_root:
            raise DriverError("cannot locate Windows PowerShell: SystemRoot is not set")
        root = Path(system_root)
        powershell = Path("WindowsPowerShell/v1.0/powershell.exe")
        exe = root / "SysWOW64" / powershell
        if not exe.is_file():
            exe = root / "System32" / powershell
        script = files("shtrih_print_sdk").joinpath("_driver_host.ps1").read_bytes()
        encoded = base64.b64encode(_BOOTSTRAP.encode("utf-16-le")).decode("ascii")
        try:
            self._process = subprocess.Popen(
                [
                    str(exe),
                    "-NoLogo",
                    "-NoProfile",
                    "-NonInteractive",
                    "-STA",
                    "-EncodedCommand",
                    encoded,
                ],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except OSError as exc:
            raise DriverError("cannot start the local AddIn.DrvLP process") from exc
        self._startup = base64.b64encode(script) + b"\n"

    def request(self, operation: str, **fields: object) -> dict[str, Any]:
        process = self._process
        if process is None or process.stdin is None or process.stdout is None:
            raise DriverError("driver bridge is not running")
        sender, receiver = process.stdin, process.stdout
        packet = self._startup + (
            json.dumps({"operation": operation, **fields}, allow_nan=False).encode(
                "ascii"
            )
            + b"\n"
        )
        self._startup = b""
        replies: Queue[bytes | OSError] = Queue(maxsize=1)

        def transfer() -> None:
            try:
                sender.write(packet)
                sender.flush()
                replies.put(receiver.readline(65537))
            except OSError as exc:
                replies.put(exc)

        worker = Thread(target=transfer, daemon=True)
        worker.start()
        try:
            reply = replies.get(timeout=self._timeout)
        except Empty as exc:
            self.close()
            worker.join()
            raise ResponseTimeoutError(f"{operation}: driver bridge timed out") from exc
        except BaseException:
            self.close()
            worker.join()
            raise
        worker.join()
        if isinstance(reply, OSError):
            self.close()
            raise DriverError(f"{operation}: driver bridge pipe failed") from reply
        try:
            result = json.loads(reply)
            if not isinstance(result, dict) or type(result.get("code")) is not int:
                raise ValueError("invalid result header")
        except (ValueError, UnicodeError) as exc:
            self.close()
            raise DriverError(
                f"{operation}: missing or invalid driver bridge reply"
            ) from exc
        return result

    def close(self, *, graceful: bool = False) -> None:
        process, self._process = self._process, None
        self._startup = b""
        if process is not None:
            if graceful:
                try:
                    process.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    pass
            if process.poll() is None:
                process.kill()
            process.wait()
            if process.stdin is not None:
                process.stdin.close()
            if process.stdout is not None:
                process.stdout.close()
