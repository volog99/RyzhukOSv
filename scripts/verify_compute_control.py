"""Verifica finale end-to-end del Control Center via HTTP reale.

Non sostituisce la suite: è la prova manuale registrata nel ledger, eseguita con
lo stesso trasporto del frontend (socket loopback + token) e senza toccare il
database di produzione.
"""

from __future__ import annotations

import json
import sys
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

from ryzhuk_os import server as server_module

PASS: list[str] = []
FAIL: list[str] = []


def check(name: str, condition: bool, detail: str = "") -> None:
    (PASS if condition else FAIL).append(
        name + (f" — {detail}" if detail and not condition else "")
    )


httpd = ThreadingHTTPServer(("127.0.0.1", 0), server_module.Handler)
httpd.daemon_threads = True
port = httpd.server_address[1]
threading.Thread(target=httpd.serve_forever, daemon=True).start()


def call(method: str, path: str, payload=None):
    url = f"http://127.0.0.1:{port}{path}"
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    if data:
        req.add_header("Content-Type", "application/json")
    req.add_header("X-Hub-Token", server_module.TOKEN)
    try:
        with urllib.request.urlopen(req, timeout=10) as response:
            return response.status, json.loads(response.read().decode())
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read().decode())


# 1. Inventario: sensori mancanti = "ignoto", mai zero.
status, inv = call("GET", "/api/compute/inventory")
check("inventario risponde", status == 200, str(status))
check("inventario ha os/cpuModel", "os" in inv and "cpuModel" in inv)

# 2. Profili: sei profili dichiarativi.
status, prof = call("GET", "/api/compute/profiles")
kinds = {row["kind"] for row in prof.get("profiles", [])}
check(
    "sei profili presenti",
    kinds == {"quiet", "balanced", "coding", "inference", "training", "maximum"},
    str(kinds),
)

# 3. Stato di controllo: kill switch, holder, lease, recovery.
status, ctl = call("GET", "/api/compute/control-state")
check("control-state risponde", status == 200, str(status))
check("kill switch inattivo all'avvio", ctl["killSwitch"]["active"] is False)
check("holder iniziale = agent", ctl["holder"] == "agent", ctl["holder"])
check("sei scenari di recovery", len(ctl["recovery"]) == 6, str(len(ctl["recovery"])))

# 4. Kill switch: rifiuta senza conferma.
status, body = call("POST", "/api/compute/kill-switch", {})
check("kill switch richiede conferma", status == 400, str(status))

# 5. Kill switch: attivazione, effetto e audit.
status, body = call(
    "POST", "/api/compute/kill-switch", {"confirm": True, "reason": "verifica"}
)
check("kill switch attivato", status == 200 and body["active"] is True, str(body))
status, ctl = call("GET", "/api/compute/control-state")
check("holder diventa umano", ctl["holder"] == "human", ctl["holder"])
check("automazione in pausa", ctl["automationPaused"] is True)
status, led = call("GET", "/api/ledger?limit=50")
actions = {row.get("action") for row in led.get("rows", [])}
check("kill switch e' auditato", "comando/kill-switch" in actions, str(actions))
status, ver = call("GET", "/api/ledger/verify")
check("catena di audit integra", ver.get("ok") is True, str(ver))

# 6. Riabilitazione esplicita.
status, body = call("POST", "/api/compute/kill-switch/release", {"confirm": True})
check("kill switch riabilitato", status == 200 and body["active"] is False, str(body))
status, ctl = call("GET", "/api/compute/control-state")
check("holder torna agente", ctl["holder"] == "agent", ctl["holder"])

# 7. Recovery: scenario noto e scenario sconosciuto.
status, body = call("GET", "/api/compute/recovery?scenario=local_disconnect")
check("recovery scenario noto", status == 200 and body["recovered"] is True, str(body))
status, body = call("GET", "/api/compute/recovery?scenario=inesistente")
check("recovery scenario ignoto rifiutato", status == 400, str(status))

# 8. Nessun segreto nelle proiezioni.
blob = json.dumps(ctl).lower()
check(
    "nessun segreto in control-state",
    not any(m in blob for m in ("secret", "password", "token", "bearer")),
)

# 9. Superficie frontend registrata.
status, body = call("GET", "/api/surfaces")
ids = {
    surface["id"]
    for section in body.get("sections", [])
    for surface in section.get("surfaces", [])
}
check("superficie org/calcolo esposta", "org/calcolo" in ids, str(sorted(ids)))

# 10. Watchdog autonomo, persistenza delle lease.
status, wd = call("GET", "/api/compute/watchdog")
check("watchdog interrogabile", status == 200 and "intervalSeconds" in wd, str(wd))
status, ctl = call("GET", "/api/compute/control-state")
check("control-state espone il watchdog", "watchdog" in ctl and "lastSweep" in ctl)
check(
    "lease persistenti (server con store)",
    ctl.get("persistent") is True,
    str(ctl.get("persistent")),
)

# 11. Una lease registrata entra sotto sorveglianza e compare nella proiezione.
status, body = call(
    "POST",
    "/api/compute/leases",
    {"leaseId": "lease-verifica", "hourlyUsd": "1.00", "budgetUsd": "2.00"},
)
check("lease registrata", status == 200, str(body))
status, body = call("GET", "/api/compute/control-state")
registrata = [row for row in body["leases"] if row["id"] == "lease-verifica"]
check("lease visibile nel Control Center", len(registrata) == 1, str(body["leases"]))
check(
    "budget esposto con due decimali",
    bool(registrata) and registrata[0]["budgetUsd"] == "2.00",
)

# 12. Il tick autonomo termina una lease fuori budget senza alcun client
# locale.
status, sweep = call("POST", "/api/compute/watchdog/tick", {"elapsedHours": 5.0})
check("tick del watchdog eseguito", status == 200, str(sweep))
check(
    "lease fuori budget terminata senza client",
    "lease-verifica" in sweep["terminated"],
    str(sweep),
)
status, body = call("GET", "/api/compute/control-state")
row = [r for r in body["leases"] if r["id"] == "lease-verifica"][0]
check(
    "stato termination_unconfirmed",
    row["state"] == "termination_unconfirmed",
    row["state"],
)
check(
    "billing distinto dalla terminazione",
    row["billingState"] != row["state"],
    row["billingState"],
)

# 13. Una lease senza budget e' rifiutata: senza budget non c'e' sorveglianza.
status, body = call("POST", "/api/compute/leases", {"leaseId": "x", "budgetUsd": 0})
check("lease senza budget rifiutata", status == 400, str(status))

httpd.shutdown()

print(f"PASS {len(PASS)}  FAIL {len(FAIL)}")
for name in PASS:
    print("  ok  " + name)
for name in FAIL:
    print("  KO  " + name)
sys.exit(1 if FAIL else 0)
