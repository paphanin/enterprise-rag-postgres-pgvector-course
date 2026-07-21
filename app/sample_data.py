from uuid import UUID

from app.ingestion import ChunkInput, ingest_document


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


def seed(connection, embedding_provider) -> None:
    for source_uri, title, chunks in SAMPLE_DOCUMENTS:
        with connection.transaction():
            connection.execute(
                "SELECT set_config('app.tenant_id', %s, true)",
                (str(DEMO_TENANT),),
            )
            exists = connection.execute(
                """
                SELECT 1 FROM documents
                WHERE tenant_id = %s AND source_uri = %s AND version = 1
                """,
                (DEMO_TENANT, source_uri),
            ).fetchone()
        if exists:
            continue
        ingest_document(
            connection,
            embedding_provider,
            tenant_id=DEMO_TENANT,
            source_uri=source_uri,
            title=title,
            version=1,
            chunks=chunks,
        )
