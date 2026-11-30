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
LOGIN_PATH = os.getenv("ALEXANDRIE_LOGIN_PATH", "/auth/login")

mcp = FastMCP("Alexandrie", host="0.0.0.0", port=8202)
client = httpx.AsyncClient()


class AlexandrieConfigurationError(Exception):
    """Raised when required Alexandrie connection settings are missing."""


def _api_url(path: str) -> str:
    if not API_URL:
        raise AlexandrieConfigurationError(
            "ALEXANDRIE_API_URL is not configured."
        )
    return f"{API_URL}/{path.lstrip('/')}"


async def ensure_auth() -> None:
    """Check the current cookie session and log in when it has expired."""
    if not USERNAME or not PASSWORD:
        raise AlexandrieConfigurationError(
            "ALEXANDRIE_USER and ALEXANDRIE_PASSWORD must be configured."
        )

    response = await client.get(_api_url("/users/me"))
    if response.status_code == httpx.codes.UNAUTHORIZED:
        login_response = await client.post(
            _api_url(LOGIN_PATH),
            json={"username": USERNAME, "password": PASSWORD},
        )
        login_response.raise_for_status()
        return

    response.raise_for_status()


async def _request(method: str, path: str, **kwargs: Any) -> httpx.Response:
    await ensure_auth()
    response = await client.request(method, _api_url(path), **kwargs)

    # The session may expire between the auth check and the requested operation.
    if response.status_code == httpx.codes.UNAUTHORIZED:
        await ensure_auth()
        response = await client.request(method, _api_url(path), **kwargs)

    response.raise_for_status()
    return response


def _unwrap_payload(payload: Any) -> Any:
    if isinstance(payload, dict) and isinstance(payload.get("data"), dict):
        return payload["data"]
    return payload


@mcp.tool()
async def create_note(
    title: str, markdown_content: str, parent_id: str | None = None
) -> str:
    """Create a note in Alexandrie.

    Args:
        title: The title to assign to the new note.
        markdown_content: The note body, formatted as Markdown.
        parent_id: Optional ID of the parent folder or node.

    Returns:
        The created note's ID and URL, or a readable error message.
    """
    payload = {"title": title, "content": markdown_content}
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
        return f"Error communicating with Alexandrie: {exc}"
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
            markdown = result.get("markdown", result.get("content"))
            if markdown is not None:
                return str(markdown)
        return json.dumps(result, ensure_ascii=False, indent=2)
    except httpx.HTTPError as exc:
        return f"Error communicating with Alexandrie: {exc}"
    except AlexandrieConfigurationError as exc:
        return f"Configuration error: {exc}"
    except ValueError as exc:
        return f"Error parsing Alexandrie response: {exc}"


@mcp.tool()
async def search_notes(query: str) -> str:
    """Search Alexandrie notes by text.

    Args:
        query: Search text to pass to Alexandrie.

    Returns:
        A JSON-formatted list of matching notes, or a readable error message.
    """
    try:
        response = await _request(
            "GET", "/nodes/search", params={"q": query}
        )
        result = _unwrap_payload(response.json())
        return json.dumps(result, ensure_ascii=False, indent=2)
    except httpx.HTTPError as exc:
        return f"Error communicating with Alexandrie: {exc}"
    except AlexandrieConfigurationError as exc:
        return f"Configuration error: {exc}"
    except ValueError as exc:
        return f"Error parsing Alexandrie response: {exc}"


if __name__ == "__main__":
    mcp.run(transport="sse")
