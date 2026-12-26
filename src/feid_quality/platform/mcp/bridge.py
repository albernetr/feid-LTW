"""The local Playwright MCP server that drives a tab of the person's own Chrome or Edge, through the «Playwright Extension»
of their browser: a site that tells automated browsers apart sees the usual one. It is a Node.js process of this machine;
one opened here can be closed here, and closes with the application."""
from __future__ import annotations

import atexit
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from .client import McpError, McpSession

PACKAGE = '@playwright/mcp@0.0.86'      # fixed: the tools of another version may take other arguments
_opened: dict[int, tuple[subprocess.Popen, Path]] = {}


def bridge_url(port: int) -> str:
    return f'http://127.0.0.1:{port}/mcp'


def running(port: int, timeout: float = 1.0) -> bool:
    """Whether an MCP server answers at that port."""
    try:
        with McpSession(bridge_url(port), timeout=timeout):
            return True
    except McpError:
        return False


def open_bridge(port: int, profile: str | None = None, timeout: float = 60) -> None:
    """ValueError, for the person, when it could not be opened. The first time, npx brings the server."""
    npx = shutil.which('npx')
    if npx is None:
        raise ValueError('Esto necesita Node.js instalado (https://nodejs.org): no se encontró «npx» en el PATH.')
    if running(port):
        raise ValueError(f'Ya hay un puente MCP abierto en el puerto {port}: ciérralo primero si quieres reiniciarlo.')
    folder = Path(tempfile.mkdtemp(prefix='feid-quality-mcp-'))      # what the server writes on its own
    command = [npx, '-y', PACKAGE, '--extension', '--host', '127.0.0.1', '--port', str(port), '--codegen', 'none',
               '--snapshot-mode', 'none', '--timeout-settle', '100', '--output-dir', str(folder), *(['--profile-dir-name', profile] if profile else [])]
    group = {'creationflags': subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW} if sys.platform == 'win32' \
        else {'start_new_session': True}
    process = subprocess.Popen(command, cwd=folder, close_fds=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, **group)
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline and process.poll() is None:
        if running(port):
            _opened[port] = (process, folder)
            return
        time.sleep(0.3)
    ended = process.poll()
    _end(process, folder)
    raise ValueError('El puente MCP no terminó de abrir a tiempo.' if ended is None else
                     f'El puente MCP no arrancó (terminó con código {ended}): ¿hay otra cosa en el puerto {port}?')


def close_bridge(port: int) -> None:
    if port not in _opened:
        raise ValueError(f'Esta aplicación no abrió ningún puente MCP en el puerto {port}: si hay uno, ciérralo a mano '
                         '(Administrador de tareas).')
    _end(*_opened.pop(port))


def _end(process: subprocess.Popen, folder: Path) -> None:
    """The launcher and the Node process it started (on Windows `npx` is a script: ending it alone leaves Node alive)."""
    if process.poll() is None:
        if sys.platform == 'win32':
            subprocess.run(['taskkill', '/PID', str(process.pid), '/T', '/F'], capture_output=True, check=False)
        else:
            os.killpg(process.pid, signal.SIGTERM)   # it was started in its own session
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
    shutil.rmtree(folder, ignore_errors=True)


@atexit.register
def _close_all() -> None:
    while _opened:
        _end(*_opened.popitem()[1])
