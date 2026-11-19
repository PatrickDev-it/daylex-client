"""Synthetic evidence round-trip through TLS; never reads or changes a lawyer's case file."""
from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import uuid
from pathlib import Path

from paperagent_server import client as agent


async def evaluate(url: str = "https://api.daylex.it") -> dict:
    session = "source-smoke-" + uuid.uuid4().hex
    data = (Path(__file__).parent / "fixtures" / "source-navigation.pdf").read_bytes()
    path = f"/v1/sessions/{session}"
    async with agent.connect(url, "/etc/paperagent/token.env") as client:
        try:
            upload = await client.post(path + "/attachments", json={"name": "quietanza.pdf", "mimeType": "application/pdf",
                                       "data": base64.b64encode(data).decode()})
            assert upload.status_code == 200, upload.status_code
            response = await client.get(path + "/source", params={"name": "quietanza.pdf", "page": 2})
            assert response.status_code == 200, response.status_code
            source = response.json()
            assert source["page"] == 2 and source["pages"] == 2 and "Pagina 2" in source["text"]
            assert source["hasOriginal"]
            assert response.headers["cache-control"] == "private, no-store"
            original = await client.get(path + "/source/file", params={"name": "quietanza.pdf"})
            assert original.status_code == 200 and original.content == data
            rejected = await client.get(path + "/source", params={"name": "quietanza.pdf", "page": 2},
                                        headers={"Authorization": ""})
            assert rejected.status_code == 401
            missing = await client.get(path + "/source", params={"name": "quietanza.pdf", "page": 3})
            assert missing.status_code == 404
            if url.startswith("https://"):
                # The reverse proxy intentionally keeps operational health off the public surface.
                async with agent.connect("http://127.0.0.1:8787", "/etc/paperagent/token.env") as local:
                    health = await agent.provenance(local)
            else:
                health = await agent.provenance(client)
        finally:
            deleted = await client.delete(path + "/attachments")
            assert deleted.status_code == 200
        removed = await client.get(path + "/source", params={"name": "quietanza.pdf"})
        assert removed.status_code == 404
    return {"passed": True, "source": health["source"], "page": 2, "pages": 2,
            "originalSha256": hashlib.sha256(data).hexdigest(), "authentication": True,
            "privateCache": True, "removedUnavailable": True}


if __name__ == "__main__":
    print(json.dumps(asyncio.run(evaluate()), ensure_ascii=False))
