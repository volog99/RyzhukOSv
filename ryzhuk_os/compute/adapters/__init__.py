"""Backend locali leggeri (Task 8): host, WSL2, Docker, Windows Sandbox.

Ogni backend rileva le proprie capacità in modo esplicito e non finge un
provisioning riuscito quando l'hypervisor o il contesto manca. La validazione
dei mount avviene PRIMA del lancio e ripetuta DENTRO l'ambiente: una radice
autorizzata non può essere evasa tramite symlink/junction.
"""

from __future__ import annotations
