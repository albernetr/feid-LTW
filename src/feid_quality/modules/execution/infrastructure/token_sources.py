"""Where an environment's token comes from (CR-7): an HTTP endpoint or a local command. The secret side of the
ports is supplied by whoever composes them (the credential store belongs to governance)."""
from __future__ import annotations

import subprocess

import httpx

from feid_quality.platform.http.client import http_client


def request(method: str, url: str, *, headers: dict, body, timeout: float) -> tuple[int, str, object]:
    try:
        with http_client(timeout=timeout, trust_env=False) as client:
            response = client.request(method, url, headers=headers, json=body if body is not None else None)
    except httpx.HTTPError as exc:
        raise ConnectionError(str(exc)) from exc
    try:
        payload = response.json()
    except ValueError:
        payload = None
    return response.status_code, response.text, payload


def run_command(command: str, *, timeout: float) -> tuple[int, str, str]:
    """Runs a command the person configured for this environment, in this machine (shell, as configured)."""
    try:
        result = subprocess.run(command, shell=True, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        raise TimeoutError(str(exc)) from exc
    return result.returncode, result.stdout, result.stderr


def post_form(url: str, *, data: dict, headers: dict, timeout: float) -> tuple[int, str, object]:
    """A form POST (application/x-www-form-urlencoded), as an OAuth 2.0 token endpoint expects."""
    try:
        with http_client(timeout=timeout, trust_env=False) as client:
            response = client.post(url, data=data, headers=headers)
    except httpx.HTTPError as exc:
        raise ConnectionError(str(exc)) from exc
    try:
        payload = response.json()
    except ValueError:
        payload = None
    return response.status_code, response.text, payload
