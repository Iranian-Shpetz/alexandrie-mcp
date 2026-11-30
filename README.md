# Alexandrie MCP Server

Standalone MCP server for connecting AI agents to a self-hosted Alexandrie
instance. It serves MCP over Server-Sent Events (SSE) on port `8202`.

## Configure

Copy `.env.example` to `.env`, then set the Alexandrie API URL and credentials:

```powershell
Copy-Item .env.example .env
```

Set `ALEXANDRIE_API_URL`, `ALEXANDRIE_USER`, and `ALEXANDRIE_PASSWORD` in
`.env`. The Alexandrie login endpoint defaults to `/auth` (with the API base
URL ending in `/api`). Set `ALEXANDRIE_LOGIN_PATH` only if your deployment
uses a different login path.

The server authenticates through Alexandrie's login endpoint and retains the
returned cookies in its HTTP client. It logs in before the first tool request
and re-authenticates if Alexandrie returns `401 Unauthorized`.

For an HTTP-only proof of concept, Alexandrie marks authentication cookies as
`Secure` by default, so they will not be sent over plain HTTP. In the
Alexandrie backend environment, set `ALLOW_UNSECURE=true` to allow cookies
over HTTP. Use this only on a trusted local network; HTTP does not encrypt
credentials or session cookies.

## Start

Build and start the container:

```sh
docker compose up -d --build
```

The MCP SSE endpoint will be available at `http://<MCP-server-IP>:8202/sse`.

## GitHub Container Registry (GHCR)

The GitHub Actions workflow publishes the image to
`ghcr.io/iranian-shpetz/alexandrie-mcp` on pushes to `main` and version tags
such as `v1.0.0`. The `latest` tag tracks the default branch. To use a specific
version, set `ALEXANDRIE_MCP_IMAGE` in `.env`:

```env
ALEXANDRIE_MCP_IMAGE=ghcr.io/iranian-shpetz/alexandrie-mcp:v1.0.0
```

For the default `latest` image (or the configured version), pull and start:

```sh
docker compose pull
docker compose up -d
```

The first published package may be private. To allow unauthenticated pulls,
change the package visibility to public in its GitHub Packages settings.
Otherwise, authenticate with GHCR on the deployment host before pulling:

```sh
docker login ghcr.io -u <github-username>
```

For local development, build from source with `docker compose up -d --build`.

## Deployment scenarios

### A. Standalone on another machine

Leave `docker-compose.yml` unchanged. Set `ALEXANDRIE_API_URL` in `.env` to
the reachable IP address and port of Alexandrie, for example:

```env
ALEXANDRIE_API_URL=http://192.168.10.48:8201/api
```

Then run `docker compose up -d --build`.

### B. Side-by-side on Alexandrie's Docker network

Ensure the external Docker network `alexandrie-network` exists and the
Alexandrie backend container is attached to it. Uncomment the `networks`
section at the bottom of `docker-compose.yml`. In `.env`, use the backend
container name as the host, for example:

```env
ALEXANDRIE_API_URL=http://alexandrie-backend:8201/api
```

Start the project with the requested Compose project name:

```sh
docker compose -p alexandrie up -d --build
```

## Connect from n8n

In n8n, add/configure an **MCP Client** node and set its server URL to:

```text
http://<MCP-server-IP>:8202/sse
```

Replace `<MCP-server-IP>` with the address of the machine running this
container. Ensure that port `8202` is reachable from n8n.

## Available tools

- `create_note`: create a private note, optionally under a parent node.
- `get_note`: retrieve a note's Markdown content.
- `search_notes`: search notes with a query of at least two characters. Optional
  `include_content` searches note bodies and returns matching excerpts;
  `limit` controls results from 1 to 100 (default 20).
