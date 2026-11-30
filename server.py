import asyncio
import json
import os
from typing import Any
from urllib.parse import quote

import httpx
from dotenv import load_dotenv
from mcp.server.fastmcp import FastMCP

load_dotenv()

API_URL = os.getenv("ALEXANDRIE_API_URL", "").rstrip("/")
USERNAME = os.getenv("ALEXANDRIE_USER", "")
PASSWORD = os.getenv("ALEXANDRIE_PASSWORD", "")
LOGIN_PATH = os.getenv("ALEXANDRIE_LOGIN_PATH", "/auth")

mcp = FastMCP("Alexandrie", host="0.0.0.0", port=8202)
client = httpx.AsyncClient()
_auth_lock = asyncio.Lock()
_authenticated = False


class AlexandrieConfigurationError(Exception):
    """Raised when required Alexandrie connection settings are missing."""


def _api_url(path: str) -> str:
    if not API_URL:
        raise AlexandrieConfigurationError(
            "ALEXANDRIE_API_URL is not configured."
        )
    return f"{API_URL}/{path.lstrip('/')}"


async def ensure_auth(force: bool = False) -> None:
    """Log in to Alexandrie when no valid cookie session is available."""
    global _authenticated

    if not USERNAME or not PASSWORD:
        raise AlexandrieConfigurationError(
            "ALEXANDRIE_USER and ALEXANDRIE_PASSWORD must be configured."
        )

    if _authenticated and not force:
        return

    async with _auth_lock:
        if _authenticated and not force:
            return

        response = await client.post(
            _api_url(LOGIN_PATH),
            data={"username": USERNAME, "password": PASSWORD},
        )
        if response.status_code == httpx.codes.ACCEPTED:
            raise AlexandrieConfigurationError(
                "Alexandrie login requires additional authentication (HTTP 202)."
            )
        response.raise_for_status()
        _authenticated = True


async def _request(method: str, path: str, **kwargs: Any) -> httpx.Response:
    global _authenticated

    await ensure_auth()
    response = await client.request(method, _api_url(path), **kwargs)

    # Alexandrie signals an expired cookie session with HTTP 401.
    if response.status_code == httpx.codes.UNAUTHORIZED:
        _authenticated = False
        await ensure_auth(force=True)
        response = await client.request(method, _api_url(path), **kwargs)

    if response.status_code == httpx.codes.UNAUTHORIZED:
        _authenticated = False
    response.raise_for_status()
    return response


def _unwrap_payload(payload: Any) -> Any:
    if isinstance(payload, dict):
        if "result" in payload:
            return payload["result"]
        if "data" in payload:
            return payload["data"]
    return payload


def _http_error_message(exc: httpx.HTTPError) -> str:
    message = f"Error communicating with Alexandrie: {exc}"
    if isinstance(exc, httpx.HTTPStatusError):
        response_body = exc.response.text.strip()
        if response_body:
            message += f"\nAlexandrie response: {response_body[:1000]}"
    return message


@mcp.tool()
async def create_note(
    title: str, markdown_content: str, parent_id: str | None = None
) -> str:
    """Create a private document note (role 3) in Alexandrie.

    Args:
        title: The title to assign to the new note.
        markdown_content: The note body, formatted as Markdown.
        parent_id: Optional ID of the parent folder or node.

    Returns:
        The created note's ID and URL, or a readable error message.
    """
    payload = {
        "name": title,
        "content": markdown_content,
        "role": 3,
        "accessibility": 1,
    }
    if parent_id is not None:
        payload["parent_id"] = parent_id

    try:
        response = await _request("POST", "/nodes", json=payload)
        result = _unwrap_payload(response.json())
        if not isinstance(result, dict):
            return f"Error: Alexandrie returned an unexpected create-note response: {result!r}"

        note_id = result.get("id")
        if note_id is None:
            return f"Error: Alexandrie response did not include a note ID: {result!r}"

        note_url = result.get("url") or f"{API_URL}/nodes/{quote(str(note_id))}"
        return f"Created note ID: {note_id}\nURL: {note_url}"
    except httpx.HTTPError as exc:
        return _http_error_message(exc)
    except AlexandrieConfigurationError as exc:
        return f"Configuration error: {exc}"
    except ValueError as exc:
        return f"Error parsing Alexandrie response: {exc}"


@mcp.tool()
async def get_note(note_id: str) -> str:
    """Retrieve a note's Markdown content from Alexandrie.

    Args:
        note_id: ID of the note to retrieve.

    Returns:
        The note's Markdown body, or a readable error message.
    """
    try:
        response = await _request(
            "GET", f"/nodes/{quote(note_id, safe='')}"
        )
        result = _unwrap_payload(response.json())
        if isinstance(result, dict):
            note = result.get("node", result)
            markdown = (
                note.get("markdown", note.get("content"))
                if isinstance(note, dict)
                else None
            )
            if markdown is not None:
                return str(markdown)
        return json.dumps(result, ensure_ascii=False, indent=2)
    except httpx.HTTPError as exc:
        return _http_error_message(exc)
    except AlexandrieConfigurationError as exc:
        return f"Configuration error: {exc}"
    except ValueError as exc:
        return f"Error parsing Alexandrie response: {exc}"


@mcp.tool()
async def search_notes(
    query: str, include_content: bool = False, limit: int = 20
) -> str:
    """Search Alexandrie notes by text.

    Args:
        query: Search text, at least two characters long.
        include_content: Also search note bodies and return matching excerpts.
        limit: Maximum number of results, from 1 to 100.

    Returns:
        A JSON-formatted list of matching notes, or a readable error message.
    """
    query = query.strip()
    if len(query) < 2:
        return "Error: Search query must be at least 2 characters."
    if not 1 <= limit <= 100:
        return "Error: Search limit must be between 1 and 100."

    try:
        response = await _request(
            "GET",
            "/nodes/search",
            params={
                "q": query,
                "content": str(include_content).lower(),
                "limit": limit,
            },
        )
        result = _unwrap_payload(response.json())
        return json.dumps(result, ensure_ascii=False, indent=2)
    except httpx.HTTPError as exc:
        return _http_error_message(exc)
    except AlexandrieConfigurationError as exc:
        return f"Configuration error: {exc}"
    except ValueError as exc:
        return f"Error parsing Alexandrie response: {exc}"


if __name__ == "__main__":
    mcp.run(transport="sse")
