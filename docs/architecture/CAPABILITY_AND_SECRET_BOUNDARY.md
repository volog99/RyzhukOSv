# Capability e Secret Broker

Ryzhuk OS ha già due confini autorevoli: permissions/gate per i permessi e
local_vault per l'accesso locale ai segreti. Questa fase li collega senza
duplicarli.

## Regola

Un agente non riceve una password, una API key o un token nel proprio contesto.
Chiede una risorsa (resource_ref) per una specifica attività. Il sistema:
1. controlla il Gate esistente;
2. crea un grant limitato ad agente + task + risorsa;
3. assegna una scadenza;
4. se serve un segreto, consegna solo un handle opaco;
5. un adapter fidato usa il segreto dentro il processo, senza restituirlo
   all'agente.

Il segreto non deve comparire in prompt, eventi, checkpoint, artefatti o log.

## Vincoli
- il grant non può essere riutilizzato da un altro agente;
- non può essere spostato su un altro task;
- non può superare la propria scadenza;
- non può bypassare Gate;
- non contiene il valore del segreto.

## Prossimo passo
Collegare il broker agli adapter MCP/tool reali. Gli adapter dovranno ricevere
un SecretHandle, non una password proveniente dal modello.
