"""Tor-based proxy helpers for Playwright collectors."""

from __future__ import annotations

import asyncio
import contextlib
import os
import socket

import structlog

logger = structlog.get_logger()

_TOR_CONTROL_HOST = os.getenv("TOR_CONTROL_HOST", "tor")
_TOR_CONTROL_PORT = int(os.getenv("TOR_CONTROL_PORT", "9051"))
_TOR_PROXY_HOST = os.getenv("TOR_PROXY_HOST", "tor")
_TOR_PROXY_PORT = int(os.getenv("TOR_PROXY_PORT", "9050"))
_TOR_PASSWORD = os.getenv("TOR_PASSWORD", "changeme")


async def renew_tor_circuit() -> bool:
    """Ask Tor for a new exit circuit and wait for it to settle."""

    try:
        reader, writer = await asyncio.wait_for(
            asyncio.open_connection(_TOR_CONTROL_HOST, _TOR_CONTROL_PORT),
            timeout=5,
        )
        try:
            writer.write(f'AUTHENTICATE "{_TOR_PASSWORD}"\r\n'.encode())
            await writer.drain()
            response = await asyncio.wait_for(reader.readline(), timeout=5)
            if not response.startswith(b"250"):
                logger.warning("tor_auth_failed", response=response.decode().strip())
                return False

            writer.write(b"SIGNAL NEWNYM\r\n")
            await writer.drain()
            response = await asyncio.wait_for(reader.readline(), timeout=5)
            if not response.startswith(b"250"):
                logger.warning("tor_newnym_failed", response=response.decode().strip())
                return False

            logger.info("tor_circuit_renewed")
            await asyncio.sleep(10)
            return True
        finally:
            writer.close()
            with contextlib.suppress(Exception):
                await writer.wait_closed()
    except Exception as exc:  # noqa: BLE001
        logger.warning("tor_control_unreachable", error=str(exc))
        return False


async def get_current_tor_ip() -> str | None:
    """Best-effort lookup of the current Tor exit IP for logging."""

    try:
        process = await asyncio.create_subprocess_exec(
            "curl",
            "--silent",
            "--show-error",
            "--socks5-hostname",
            f"{_TOR_PROXY_HOST}:{_TOR_PROXY_PORT}",
            "https://api.ipify.org",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, _ = await asyncio.wait_for(process.communicate(), timeout=10)
        if process.returncode == 0:
            return stdout.decode().strip() or None
    except Exception:  # noqa: BLE001
        return None
    return None


def is_blocked(page_content: str) -> bool:
    """Heuristic for Google block or CAPTCHA pages."""

    block_signals = [
        "unusual traffic",
        "nossa/nossos sistemas detectaram",
        "detected unusual traffic",
        "captcha",
        "recaptcha",
        "por favor, resolva",
        "prove you're not a robot",
        "/sorry/index",
    ]
    content_lower = page_content.lower()
    return any(signal in content_lower for signal in block_signals)


def tor_proxy_config() -> dict[str, str]:
    """Return the Playwright proxy config for the Tor SOCKS5 endpoint."""

    return {"server": f"socks5://{_TOR_PROXY_HOST}:{_TOR_PROXY_PORT}"}


def is_tor_available() -> bool:
    """Check whether the Tor SOCKS5 endpoint is reachable."""

    try:
        with socket.create_connection((_TOR_PROXY_HOST, _TOR_PROXY_PORT), timeout=3):
            return True
    except OSError:
        return False
