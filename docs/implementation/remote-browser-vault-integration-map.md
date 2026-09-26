# Remote, Browser & Vault — mappa di integrazione

| Responsabilità | Componente riusato | Estensione |
|---|---|---|
| Policy/approvazioni | `Hub.gate`, `permissions`, `security_controls` | intent e lease tipizzati, deny-by-default |
| Compute/desktop | `ryzhuk_os/compute`, `desktop.py`, terminal sessions | host e browser in scope di lease |
| Redazione | `guardrails.py` | taint prima dell’egress API |
| Segreti/audit | `Store`, ledger e secret protection | Vault locale secretless, audit solo redatto |

Non vengono creati un secondo policy engine, un audit store o una API per
leggere segreti. Gli adapter SSH e Playwright reali sono capability opzionali.
