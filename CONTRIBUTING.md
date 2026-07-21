# Contributing

Thank you for improving this educational project.

## Before opening a pull request

1. Keep examples runnable without paid services.
2. Distinguish educational simplifications from production recommendations.
3. Prefer primary documentation for technical claims.
4. Avoid committing credentials, real company data, or confidential documents.
5. Run:

```bash
python -m unittest discover -s tests -v
python -m compileall app tests
docker compose config --quiet
```

## Pull-request description

Explain the learning problem, the proposed change, how it was tested, and any production caveats.
