import json
import unittest
from urllib.parse import parse_qs

import httpx

import server


class AlexandrieAuthenticationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.requests = []
        self.login_count = 0
        self.node_payload = None
        self.original_client = server.client
        self.original_api_url = server.API_URL
        self.original_username = server.USERNAME
        self.original_password = server.PASSWORD
        self.original_login_path = server.LOGIN_PATH
        self.original_authenticated = server._authenticated

        async def handler(request: httpx.Request) -> httpx.Response:
            self.requests.append(request)
            if request.url.path == "/api/auth":
                self.login_count += 1
                credentials = parse_qs(request.content.decode())
                if credentials != {
                    "username": ["test-user"],
                    "password": ["test-password"],
                }:
                    return httpx.Response(400)
                return httpx.Response(
                    200,
                    headers={
                        "Set-Cookie": (
                            f"Authorization=test-token-{self.login_count}; "
                            "Path=/; HttpOnly"
                        )
                    },
                )

            if request.url.path == "/api/nodes/search":
                cookie = request.headers.get("cookie")
                if cookie == "Authorization=test-token-1":
                    return httpx.Response(401)
                if cookie == "Authorization=test-token-2":
                    return httpx.Response(
                        200, json={"status": "success", "result": []}
                    )

            if request.url.path == "/api/nodes/123":
                return httpx.Response(
                    200,
                    json={
                        "status": "success",
                        "result": {
                            "node": {"id": "123", "content": "# Note"},
                            "permissions": [],
                        },
                    },
                )

            if request.url.path == "/api/nodes" and request.method == "POST":
                self.node_payload = json.loads(request.content)
                if not self.node_payload.get("name"):
                    return httpx.Response(400, text="name is required")
                return httpx.Response(
                    200,
                    json={
                        "status": "success",
                        "result": {"id": "123", "name": self.node_payload["name"]},
                    },
                )

            return httpx.Response(404)

        server.client = httpx.AsyncClient(
            transport=httpx.MockTransport(handler)
        )
        server.API_URL = "http://alexandrie.test/api"
        server.USERNAME = "test-user"
        server.PASSWORD = "test-password"
        server.LOGIN_PATH = "/auth"
        server._authenticated = False

    async def asyncTearDown(self) -> None:
        await server.client.aclose()
        server.client = self.original_client
        server.API_URL = self.original_api_url
        server.USERNAME = self.original_username
        server.PASSWORD = self.original_password
        server.LOGIN_PATH = self.original_login_path
        server._authenticated = self.original_authenticated

    async def test_login_uses_api_auth_endpoint_and_cookie_session(self) -> None:
        response = await server._request("GET", "/nodes/search", params={"q": "hi"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [request.url.path for request in self.requests],
            ["/api/auth", "/api/nodes/search", "/api/auth", "/api/nodes/search"],
        )
        self.assertEqual(self.requests[0].method, "POST")
        self.assertEqual(
            parse_qs(self.requests[0].content.decode()),
            {"username": ["test-user"], "password": ["test-password"]},
        )
        self.assertEqual(
            self.requests[1].headers.get("cookie"), "Authorization=test-token-1"
        )
        self.assertEqual(
            self.requests[3].headers.get("cookie"), "Authorization=test-token-2"
        )

    async def test_create_note_maps_title_to_backend_name(self) -> None:
        result = await server.create_note("A title", "Markdown body")

        self.assertIn("Created note ID: 123", result)
        self.assertEqual(
            self.node_payload,
            {
                "name": "A title",
                "content": "Markdown body",
                "role": 3,
                "accessibility": 1,
            },
        )

    async def test_create_note_includes_api_validation_error(self) -> None:
        result = await server.create_note("", "Markdown body")

        self.assertIn("400 Bad Request", result)
        self.assertIn("Alexandrie response: name is required", result)

    async def test_get_note_extracts_markdown_from_api_result(self) -> None:
        result = await server.get_note("123")

        self.assertEqual(result, "# Note")

    async def test_search_notes_passes_supported_search_options(self) -> None:
        result = await server.search_notes(
            "query text", include_content=True, limit=7
        )

        self.assertEqual(result, "[]")
        search_request = self.requests[-1]
        self.assertEqual(search_request.url.path, "/api/nodes/search")
        self.assertEqual(
            dict(search_request.url.params),
            {"q": "query text", "content": "true", "limit": "7"},
        )

    async def test_search_notes_rejects_invalid_query_or_limit(self) -> None:
        short_query = await server.search_notes("x")
        invalid_limit = await server.search_notes("query", limit=101)

        self.assertIn("at least 2 characters", short_query)
        self.assertIn("between 1 and 100", invalid_limit)
        self.assertEqual(self.requests, [])


if __name__ == "__main__":
    unittest.main()
