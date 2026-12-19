# MAOE working context

- Start with [006 official Web and login](docs/native.md). DSH Skills, Jobs and Storage handle bounded deliverables. Confirmed requests can incur charges. Do not replay unresolved provider calls.
- The official DSH Web CLI hosts MAOE at /maoe/ as an authenticated Cordis plugin. The old 005 host is for regression only. Keep credentials, unrelated personal memories and operational data out of Git.

- Historical workspace 004 used the installed DSH runtime and three opt-in cloud providers. Read [council operations](docs/council.md) before running any live integration check. Browser replay and default test commands are offline.
- Workspace 003 local discussion still uses one Qwen model or rules.

## Python CLI 0.2

- Task execution lives in src/maoe/orchestrator and runtime/journal.py.
- Metadata compilation lives in compiler, registry and experiments.
- Offline and opt-in local trials live in src/maoe/benchmarks.
- The execution journal and the legacy planning store use separate schemas.
- No arbitrary shell adapter, paid provider, cross-run cache or production connector is enabled.
- Re-run the locked tests and refer to docs/validation.md for measured evidence.
