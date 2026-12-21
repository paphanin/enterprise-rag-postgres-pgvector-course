from uuid import UUID

from app.db import ingest_connection
from app.ingestion import ChunkInput, prepare, publish


DEMO_TENANT = UUID("00000000-0000-0000-0000-000000000001")

SAMPLE_DOCUMENTS = (
    (
        "policy://identity/password-reset",
        "Password reset policy",
        [
            ChunkInput(
                "Employees can reset a forgotten account password from the identity portal.",
                {"section": "Self-service reset"},
            ),
            ChunkInput(
                "Contact the service desk when login recovery or credential verification fails.",
                {"section": "Escalation"},
            ),
        ],
    ),
    (
        "manual://network/vpn",
        "Remote-access VPN guide",
        [
            ChunkInput(
                "Connect to the company VPN before opening internal systems from a remote network.",
                {"section": "Connection"},
            )
        ],
    ),
    (
        "policy://finance/travel-expenses",
        "Travel expense policy",
        [
            ChunkInput(
                "Attach a receipt to each travel reimbursement claim before submitting the expense.",
                {"section": "Receipts"},
            )
        ],
    ),
)


def seed(embedding_provider) -> None:
    documents = [
        prepare(embedding_provider, source_uri=uri, title=title, chunks=chunks)
        for uri, title, chunks in SAMPLE_DOCUMENTS
    ]
    with ingest_connection() as connection:
        publish(
            connection, tenant_id=DEMO_TENANT, model=embedding_provider.name, documents=documents
        )
