from dataclasses import dataclass

import httpx

from app.config import get_settings


@dataclass
class RagFlowChunk:
    chunk_id: str
    document_id: str
    content: str
    score: float
    document_name: str | None = None


@dataclass
class RagFlowDataset:
    id: str
    name: str
    permission: str


class RagFlowClient:
    def __init__(
        self,
        base_url: str | None = None,
        api_key: str | None = None,
        timeout: float = 60.0,
    ):
        settings = get_settings()
        self._base_url = (base_url or settings.ragflow_base_url).rstrip("/")
        self._api_key = api_key or settings.ragflow_api_key or ""
        self._timeout = timeout

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        return headers

    def retrieve(
        self,
        question: str,
        dataset_ids: list[str],
        document_ids: list[str] | None = None,
        top_k: int | None = None,
    ) -> list[RagFlowChunk]:
        settings = get_settings()
        payload: dict = {
            "question": question,
            "dataset_ids": dataset_ids,
            "top_k": top_k or settings.ragflow_top_k,
        }
        if document_ids:
            payload["document_ids"] = document_ids

        with httpx.Client(timeout=self._timeout) as client:
            resp = client.post(
                f"{self._base_url}/api/v1/retrieval",
                headers=self._headers(),
                json=payload,
            )
            resp.raise_for_status()
            body = resp.json()

        if body.get("code") != 0:
            msg = body.get("message", "ragflow retrieval failed")
            raise RuntimeError(msg)

        chunks = body.get("data", {}).get("chunks") or []
        hits: list[RagFlowChunk] = []
        for row in chunks:
            hits.append(
                RagFlowChunk(
                    chunk_id=str(row.get("id", "")),
                    document_id=str(row.get("document_id", "")),
                    content=str(row.get("content", "")),
                    score=float(row.get("similarity", 0.0)),
                    document_name=row.get("document_keyword"),
                )
            )
        return hits

    def list_datasets(
        self, page: int = 1, page_size: int = 100
    ) -> list[RagFlowDataset]:
        with httpx.Client(timeout=self._timeout) as client:
            resp = client.get(
                f"{self._base_url}/api/v1/datasets",
                headers=self._headers(),
                params={"page": page, "page_size": page_size},
            )
            resp.raise_for_status()
            body = resp.json()
        if body.get("code") != 0:
            raise RuntimeError(body.get("message", "list datasets failed"))
        return [
            RagFlowDataset(
                id=str(row["id"]),
                name=str(row.get("name", "")),
                permission=str(row.get("permission", "me")),
            )
            for row in body.get("data") or []
        ]

    def health_check(self) -> bool:
        try:
            with httpx.Client(timeout=5.0) as client:
                resp = client.get(
                    f"{self._base_url}/api/v1/datasets",
                    headers=self._headers(),
                    params={"page": 1, "page_size": 1},
                )
                if resp.status_code != 200:
                    return False
                body = resp.json()
                return body.get("code") == 0
        except httpx.HTTPError:
            return False

    def create_dataset(self, name: str, description: str = "") -> str:
        """Create a new dataset. Returns the dataset ID."""
        payload = {"name": name}
        if description:
            payload["description"] = description
        with httpx.Client(timeout=self._timeout) as client:
            resp = client.post(
                f"{self._base_url}/api/v1/datasets",
                headers=self._headers(),
                json=payload,
            )
            resp.raise_for_status()
            body = resp.json()
        if body.get("code") != 0:
            raise RuntimeError(body.get("message", "create dataset failed"))
        return str(body["data"]["id"])

    def upload_text(self, dataset_id: str, title: str, content: str) -> str:
        """Upload text content as a document to a dataset. Returns the document ID."""
        import tempfile, os
        tmp = tempfile.NamedTemporaryFile(mode="w", suffix=".md", delete=False, encoding="utf-8")
        try:
            tmp.write(content)
            tmp.close()
            with httpx.Client(timeout=self._timeout) as client:
                with open(tmp.name, "rb") as f:
                    resp = client.post(
                        f"{self._base_url}/api/v1/datasets/{dataset_id}/documents",
                        files={"file": (f"{title}.md", f, "text/markdown")},
                        headers={"Authorization": self._headers().get("Authorization", "")},
                    )
                    resp.raise_for_status()
                    body = resp.json()
            if body.get("code") != 0:
                raise RuntimeError(body.get("message", "upload failed"))
            docs = body.get("data", [])
            if docs:
                return str(docs[0].get("id", ""))
            return "uploaded"
        finally:
            os.unlink(tmp.name)
