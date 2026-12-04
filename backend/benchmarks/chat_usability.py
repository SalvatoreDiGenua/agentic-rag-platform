# Una nuova richiesta attraversa instradamento, retrieval e cronologia. Con una
# conversazione esistente la prova riparte dalla verifica delle citazioni persistite.

"""Exercise real gateway routing, retrieval, persisted citations and PDF delivery."""

import argparse
import json
import time
from pathlib import Path

import httpx

from app.config import get_settings
from app.security.sessions import COOKIE_NAME, create_session


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--conversation-id")
    parser.add_argument(
        "--query",
        default="Nel capitolo Transparency del Code of Practice per i modelli di IA per finalità generali, a chi è destinata la documentazione del modello?",
    )
    parser.add_argument("--report", default="../docs/audits/2026-11-12-chat-live.json")
    args = parser.parse_args()
    settings = get_settings()
    query = args.query
    started = time.perf_counter()
    result = {"real_gateway": True, "base_url": "http://127.0.0.1:8012"}
    cookie = create_session(
        settings.auth_username, settings.auth_session_secret.get_secret_value()
    )
    with httpx.Client(
        base_url=result["base_url"], cookies={COOKIE_NAME: cookie}, timeout=600
    ) as client:
        client.get("/auth/me").raise_for_status()
        configured = client.put(
            "/agent-settings",
            json={"active_agent": "langgraph", "retrieval_mode": "vector"},
        )
        configured.raise_for_status()
        if args.conversation_id:
            conversation = args.conversation_id
        else:
            response = client.post(
                "/conversations/start", json={"query": query, "mode": "automatic"}
            )
            response.raise_for_status()
            routed = response.json()
            result["routing_status"] = routed["status"]
            result["routing_elapsed_ms"] = routed["elapsed_ms"]
            print(json.dumps({"routing_status": routed["status"]}), flush=True)
            assert routed["status"] == "selected", routed
            conversation = routed["conversation"]["id"]
        result["conversation_id"] = conversation
        if not args.conversation_id:
            response = client.post(
                f"/conversations/{conversation}/messages/stream", json={"query": query}
            )
            response.raise_for_status()
            events = [
                json.loads(line) for line in response.text.splitlines() if line.strip()
            ]
            assert not any(e["type"] == "error" for e in events), events
            done = next(e for e in events if e["type"] == "done")
            result["verification_status"] = done["verification_status"]
            result["stream_citations"] = sum(
                len(e["references"]) for e in events if e["type"] == "citations"
            )
        response = client.get(f"/conversations/{conversation}")
        response.raise_for_status()
        saved = response.json()
        result["collection_id"] = saved["collection_id"]
        assistant = next(m for m in saved["messages"] if m["role"] == "assistant")
        resources = assistant["resources"]
        result["persisted_resources"] = len(resources)
        result["verification_status"] = assistant["verification_status"]
        if not resources:
            result["elapsed_seconds"] = round(time.perf_counter() - started, 3)
            Path(args.report).write_text(json.dumps(result, indent=2), encoding="utf-8")
            raise AssertionError(
                "No persisted resources; see verification_status in report."
            )
        assert args.conversation_id or result["stream_citations"] > 0
        checked = set()
        for resource in resources:
            document_id = resource["document_id"]
            if document_id not in checked:
                pdf = client.get(f"/documents/{document_id}/file")
                pdf.raise_for_status()
                assert pdf.content.startswith(b"%PDF-")
                checked.add(document_id)
        result["pdfs_delivered"] = len(checked)
        result["elapsed_seconds"] = round(time.perf_counter() - started, 3)
        Path(args.report).write_text(json.dumps(result, indent=2), encoding="utf-8")
        print(json.dumps(result), flush=True)


if __name__ == "__main__":
    main()
