# CRM setup and checks

Scripts that set up the CRM in the ERP (Odoo Community) and check it. They use the admin API key from `data-generator/.env` (not published) and print no secrets. Background: [architecture](../docs/architecture.md), decision D11 in [decisions](../docs/decisions.md).

| Script | What it does |
| --- | --- |
| `k1_einrichten.py` | Installs CRM, sets stages, loss reasons and tags, and creates a read-only CRM group for the agent |
| `k2_testdaten.py` | Creates three sales people and 41 opportunities derived from the quotes since July 2026, with the built-in test cases C1 to C4 ([tests/prueffaelle.md](../tests/prueffaelle.md)) |
| `k2_pruefen.py` | Checks the test data: counts, stages, owners, C1 to C4. Opportunities created later by the agent are ignored |
| `pipeline_fakten_pruefen.py` | Checks the fact script of the skill `pipeline-bericht` against fixed expected values (20 checks) |

The CRM tools the agent writes with live in the [tool server](../werkzeug-server/).
