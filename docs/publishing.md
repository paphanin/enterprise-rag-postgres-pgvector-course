# Publishing on GitHub

## 1. Review identity and license

Before publishing, verify the author name in `LICENSE` and `CITATION.cff`. MIT permits reuse with attribution and without warranty. Choose another license before publishing if that is not your intent.

## 2. Scan the repository

Confirm that `.env` is ignored and that the repository contains no credentials, private documents, customer names, or internal infrastructure details.

```bash
git status --short
git check-ignore .env
```

## 3. Validate locally

```bash
make test
docker compose config --quiet
docker compose up --build -d
docker compose exec api python -m app.cli seed
docker compose exec api python -m app.cli search "How do I reset my password?"
docker compose down
```

## 4. Create the repository

Using GitHub's website, create an empty repository without an automatically generated README, license, or `.gitignore. Then run:

```bash
git init
git add .
git commit -m "Publish enterprise RAG educational course"
git branch -M main
git remote add origin https://github.com/YOUR-ACCOUNT/YOUR-REPOSITORY.git
git push -u origin main
```

## 5. Configure repository features

- Add the topics `rag`, `postgresql`, `pgvector`, `docker`, and `education`.
- Enable Issues and Discussions if you want learner questions.
- Enable Dependabot and secret scanning where available.
- Add branch protection requiring the CI workflow before merge.
- Create a release containing the slide deck and narration script.

## 6. Suggested repository description

> A runnable course on enterprise RAG storage, transactional ingestion, hybrid retrieval, tenant isolation, and connection pooling with PostgreSQL, pgvector, and Docker.
