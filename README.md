# P2P document validation

## Development

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and run
the following commands from the repository root.

```sh
uv sync --locked
uv run pre-commit install
```

uv uses Python 3.14 from `.python-version` and creates `.venv` with the
development tools included. Select this environment in your editor.

## Run

Create a local `.env` from `.env.example` if needed. Configure the bucket,
partners, OpenAI key and AWS credentials before running the workflow.
Each run resets the local validation workspace.

```sh
uv run main.py
```

## Checks

```sh
uv run python -m pytest -q
uv run pre-commit run --all-files
```

## Dependencies

Declare dependencies in `pyproject.toml` using `uv add <package>` or
`uv add --dev <package>`. Commit the generated `uv.lock` alongside the
manifest. For a runtime-only environment, use `uv sync --locked --no-dev`
and `uv run --locked --no-dev main.py`.
