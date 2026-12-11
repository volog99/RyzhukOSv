"""AS0, criteri 7 e 9: capacita' «Ambienti e sessioni», gestore come agente e `authorize`.

Tre attori (spec 4): il capo non passa mai dal Gate e scrive solo il registro; la regia passa
sempre da `Gate.check`; il gestore legge solo `Gate.allows`, mai `check` ne' `ask`.
"""

from __future__ import annotations

import pytest

from ryzhuk_os import permissions
from ryzhuk_os.gate import Denied, Gate
from ryzhuk_os.permissions import ASK, OFF, ON, Actor, ProposalRequired, authorize
from ryzhuk_os.store import Store

NUOVE = {
    "ambienti_lettura",
    "ambienti_gestione",
    "ambienti_segreti",
    "ambienti_elimina",
    "sessioni_lettura",
    "sessioni_avvio",
    "sessioni_input",
    "sessioni_controllo",
    "sessioni_congela",
    "gestore_lettura",
    "gestore_controllo",
}


@pytest.fixture
def store(tmp_path):
    archivio = Store(tmp_path / "archivio" / "hub.sqlite3")
    yield archivio
    archivio.close()


def righe(store) -> list[dict]:
    return list(reversed(store.ledger.read(limit=50)))


class GateVietato:
    """Il capo non deve toccare il Gate: qualunque uso fallisce il test."""

    def __getattr__(self, nome):
        raise AssertionError(f"il capo non passa dal Gate (usato {nome})")


class GateDelGestore:
    """Gate finto per il gestore: risponde `allows`, fallisce su `check` e `ask`."""

    def __init__(self, livello=ON, freno=False, fermi=()):
        self.livello = livello
        self.freno = freno
        self.agent_paused = (lambda agent_id: agent_id in fermi) if fermi is not None else None
        self.letti: list[tuple[str, str]] = []

    def allows(self, agent, key):
        self.letti.append((agent["id"], key))
        return self.livello

    def paused(self):
        return self.freno

    def check(self, *a, **k):
        raise AssertionError("il gestore non chiama mai Gate.check")

    def ask(self, *a, **k):
        raise AssertionError("il gestore non chiama mai Gate.ask")


class GateRegistrato(Gate):
    """Il Gate vero, con `ask` a risposta fissa e le chiamate contate."""

    def __init__(self, store, risposta=True):
        super().__init__(store, lambda _evento: None)
        self.risposta = risposta
        self.controlli: list[tuple[str, str]] = []
        self.domande = 0

    def check(self, agent, key, detail="", subkey="", alert_detail=None, actor=""):
        self.controlli.append((agent["id"], key))
        return super().check(agent, key, detail, subkey, alert_detail, actor=actor)

    def ask(self, agent, key, detail, alert_detail=None):
        self.domande += 1
        return self.risposta


# --- capacita' --------------------------------------------------------------------------


def test_undici_capacita_nuove_spente_di_base():
    gruppo = [c for c in permissions.CAPABILITIES if c.group == "Ambienti e sessioni"]
    assert {c.key for c in gruppo} == NUOVE
    for capacita in gruppo:
        assert capacita.default == OFF and capacita.ready
        assert capacita.label and capacita.help


def test_pannello_mostra_il_gruppo(store):
    pannello = permissions.panel(store, [])
    assert "Ambienti e sessioni" in pannello["groups"]
    assert all(pannello["global"][chiave] == OFF for chiave in NUOVE)


# --- gestore come agente ----------------------------------------------------------------


def test_manager_agent_forma_e_livello_effettivo(store):
    store.set_setting("cap.sessioni_controllo", ASK)
    store.set_setting(
        "agent_permessi." + permissions.MANAGER_AGENT_ID,
        {"sessioni_controllo": ON, "sessioni_congela": ON, "inventata": ON, "rispondere": "boh"},
    )
    agente = permissions.manager_agent(store)
    assert agente["id"] == "ryzhuk-session-manager"
    assert agente["name"]
    livelli = agente["params"]["permessi"]
    # min(memorizzato, generale): il generale ASK vince sull'ON memorizzato
    assert livelli["sessioni_controllo"] == ASK
    # generale OFF (predefinito): resta OFF
    assert livelli["sessioni_congela"] == OFF
    assert "inventata" not in livelli and "rispondere" not in livelli


def test_manager_agent_divieti_fissi_anche_con_tutto_acceso(store):
    for chiave in NUOVE:
        store.set_setting("cap." + chiave, ON)
    store.set_setting(
        "agent_permessi." + permissions.MANAGER_AGENT_ID, {chiave: ON for chiave in NUOVE}
    )
    agente = permissions.manager_agent(store)
    for chiave in ("ambienti_elimina", "sessioni_input", "gestore_controllo"):
        assert permissions.state(store, agente, chiave) == OFF
    assert permissions.state(store, agente, "ambienti_segreti") == ASK
    assert permissions.state(store, agente, "sessioni_controllo") == ON


def test_manager_agent_senza_impostazioni_o_con_valore_rotto(store):
    assert permissions.manager_agent(store)["params"]["permessi"]["sessioni_input"] == OFF
    store.set_setting("agent_permessi." + permissions.MANAGER_AGENT_ID, "rotto")
    assert permissions.manager_agent(store)["id"] == permissions.MANAGER_AGENT_ID


def test_assistant_agent_invariato(store):
    store.set_setting("cap.memoria", ASK)
    permissions.set_assistant_levels(store, {"memoria": ON})
    assert permissions.assistant_levels(store)["memoria"] == ASK


# --- attori -----------------------------------------------------------------------------


def test_attore_sconosciuto_rifiutato_alla_nascita():
    with pytest.raises(ValueError):
        Actor("ospite")
    assert Actor("capo").kind == "capo"


def test_authorize_senza_attore_valido_rifiuta_e_registra(store):
    with pytest.raises(Denied):
        authorize(store, GateVietato(), None, "sessioni_lettura", "elenco")
    assert righe(store)[-1]["outcome"] == "rifiutato"


@pytest.mark.parametrize("attore", ["capo", "regia", "gestore"])
@pytest.mark.parametrize("capacita", ["", "inventata", None])
def test_capacita_sconosciuta_rifiutata_per_tutti(store, attore, capacita):
    with pytest.raises(Denied):
        authorize(store, GateDelGestore(), Actor(attore), capacita, "x")
    assert righe(store)[-1]["outcome"] == "rifiutato"


# --- capo -------------------------------------------------------------------------------


@pytest.mark.parametrize("dettaglio", ["ambiente env-1", "", None])
def test_capo_scrive_solo_il_registro(store, dettaglio):
    authorize(store, GateVietato(), Actor("capo"), "ambienti_elimina", dettaglio)
    riga = righe(store)[-1]
    assert (riga["actor"], riga["action"], riga["outcome"]) == ("capo", "ambienti_elimina", "fatto")
    assert riga["detail"] == (dettaglio or "")


def test_capo_non_usa_capacita_non_pronte(store):
    with pytest.raises(Denied):
        authorize(store, GateVietato(), Actor("capo"), "compute", "vm")


# --- regia ------------------------------------------------------------------------------


def _regia(store, chiave, livello):
    store.set_setting("cap." + chiave, livello)
    permissions.set_assistant_levels(store, {chiave: livello})


def test_regia_libero_passa_da_gate_check(store):
    _regia(store, "sessioni_avvio", ON)
    gate = GateRegistrato(store)
    authorize(store, gate, Actor("regia"), "sessioni_avvio", "env-1 codex")
    assert gate.controlli == [(permissions.ASSISTANT_AGENT_ID, "sessioni_avvio")]
    assert gate.domande == 0
    riga = righe(store)[-1]
    assert (riga["actorId"], riga["outcome"]) == (permissions.ASSISTANT_AGENT_ID, "fatto")


def test_regia_chiedi_attende_la_risposta(store):
    _regia(store, "sessioni_controllo", ASK)
    gate = GateRegistrato(store, risposta=True)
    authorize(store, gate, Actor("regia"), "sessioni_controllo", "pausa ses-1")
    assert gate.domande == 1 and righe(store)[-1]["outcome"] == "approvato"
    gate.risposta = False
    with pytest.raises(Denied):
        authorize(store, gate, Actor("regia"), "sessioni_controllo", "stop ses-1")
    assert righe(store)[-1]["outcome"] == "negato"


def test_regia_spento_non_parte(store):
    gate = GateRegistrato(store)
    with pytest.raises(Denied):
        authorize(store, gate, Actor("regia"), "sessioni_avvio", "env-1")
    assert gate.domande == 0 and righe(store)[-1]["outcome"] == "rifiutato"


def test_regia_non_supera_il_generale(store):
    store.set_setting("cap.sessioni_input", OFF)
    permissions.set_assistant_levels(store, {"sessioni_input": ON})
    with pytest.raises(Denied):
        authorize(store, GateRegistrato(store), Actor("regia"), "sessioni_input", "ls")


def test_regia_mai_soglie_del_gestore(store):
    _regia(store, "gestore_controllo", ON)
    gate = GateRegistrato(store)
    with pytest.raises(Denied):
        authorize(store, gate, Actor("regia"), "gestore_controllo", "soglie")
    assert gate.controlli == [] and righe(store)[-1]["outcome"] == "rifiutato"


def test_regia_segreti_sempre_con_domanda(store):
    _regia(store, "ambienti_segreti", ON)
    gate = GateRegistrato(store, risposta=True)
    authorize(store, gate, Actor("regia"), "ambienti_segreti", "env-1: a1b2c3d4e5f6")
    assert gate.domande == 1


def test_fuori_recinto_chiede_sempre(store):
    # spec 5: «chiedi, sempre, a ogni avvio», anche se il pannello lo mette su libero
    _regia(store, "fuori_recinto", ON)
    gate = GateRegistrato(store, risposta=True)
    authorize(store, gate, Actor("regia"), "fuori_recinto", "env-1 senza Docker")
    assert gate.domande == 1
    with pytest.raises(ProposalRequired):
        authorize(store, GateDelGestore(ON), Actor("gestore"), "fuori_recinto", "ripresa")


AGISCONO = [
    "ambienti_gestione",
    "ambienti_segreti",
    "ambienti_elimina",
    "sessioni_avvio",
    "sessioni_input",
    "fuori_recinto",
    # comprende anche scongela, che farebbe ripartire processi (spec 6.1)
    "sessioni_congela",
]
LIBERE_COL_FRENO = [
    "ambienti_lettura",
    "sessioni_lettura",
    "gestore_lettura",
    "sessioni_controllo",
]


def _gate_fermo(store, come):
    gate = GateRegistrato(store)
    if come == "freno":
        store.set_setting("pausa", True)
    else:
        gate.agent_paused = lambda agent_id: agent_id == permissions.ASSISTANT_AGENT_ID
    return gate


@pytest.mark.parametrize("come", ["freno", "pausa_agente"])
@pytest.mark.parametrize("chiave", AGISCONO)
def test_regia_col_freno_non_agisce(store, chiave, come):
    # spec 6.1, 7 e criterio 35: freno generale e pausa S14b bloccano chi agisce
    _regia(store, chiave, ON)
    gate = _gate_fermo(store, come)
    with pytest.raises(Denied):
        authorize(store, gate, Actor("regia"), chiave, "env-1")
    assert gate.controlli == [] and gate.domande == 0
    riga = righe(store)[-1]
    assert (riga["action"], riga["outcome"], riga["actor"]) == (chiave, "rifiutato", "regia")


@pytest.mark.parametrize("come", ["freno", "pausa_agente"])
@pytest.mark.parametrize("chiave", LIBERE_COL_FRENO)
def test_regia_col_freno_legge_ferma_e_congela(store, chiave, come):
    _regia(store, chiave, ON)
    gate = _gate_fermo(store, come)
    authorize(store, gate, Actor("regia"), chiave, "ses-1")
    assert gate.controlli == [(permissions.ASSISTANT_AGENT_ID, chiave)]
    assert righe(store)[-1]["outcome"] == "fatto"


def test_regia_pausa_di_un_altro_agente_non_conta(store):
    _regia(store, "sessioni_avvio", ON)
    gate = GateRegistrato(store)
    gate.agent_paused = lambda agent_id: agent_id == "altro"
    authorize(store, gate, Actor("regia"), "sessioni_avvio", "env-1")
    assert righe(store)[-1]["outcome"] == "fatto"


@pytest.mark.parametrize("chiave", ["sessioni_avvio", "sessioni_lettura"])
def test_regia_un_solo_attore_nel_registro(store, chiave):
    # ogni riga della regia, che passi o no da Gate.check, ha attore «regia»
    _regia(store, chiave, ON)
    authorize(store, GateRegistrato(store), Actor("regia"), chiave, "x")
    store.set_setting("cap." + chiave, OFF)
    with pytest.raises(Denied):
        authorize(store, GateRegistrato(store), Actor("regia"), chiave, "x")
    _regia(store, "gestore_controllo", ON)
    with pytest.raises(Denied):
        authorize(store, GateRegistrato(store), Actor("regia"), "gestore_controllo", "x")
    assert [r["actor"] for r in righe(store)[-3:]] == ["regia"] * 3


def test_gate_check_senza_attore_resta_agente(store):
    _regia(store, "sessioni_lettura", ON)
    agente = permissions.assistant_agent(store)
    Gate(store, lambda _e: None).check(agente, "sessioni_lettura", "x")
    assert righe(store)[-1]["actor"] == "agente"


def test_regia_puo_eliminare_col_livello_del_capo(store):
    _regia(store, "ambienti_elimina", ON)
    authorize(store, GateRegistrato(store), Actor("regia"), "ambienti_elimina", "env-1")
    assert righe(store)[-1]["outcome"] == "fatto"


# --- gestore ----------------------------------------------------------------------------


def test_gestore_libero_agisce_senza_check_ne_ask(store):
    gate = GateDelGestore(ON)
    authorize(store, gate, Actor("gestore"), "sessioni_controllo", "R1 pausa ses-1")
    assert gate.letti == [(permissions.MANAGER_AGENT_ID, "sessioni_controllo")]
    riga = righe(store)[-1]
    assert (riga["actorId"], riga["action"], riga["outcome"]) == (
        permissions.MANAGER_AGENT_ID,
        "sessioni_controllo",
        "fatto",
    )


def test_gestore_chiedi_diventa_proposta(store):
    with pytest.raises(ProposalRequired) as preso:
        authorize(store, GateDelGestore(ASK), Actor("gestore"), "sessioni_controllo", "R5")
    assert preso.value.capability == "sessioni_controllo"
    assert preso.value.detail == "R5"
    assert righe(store)[-1]["outcome"] == "proposta"


@pytest.mark.parametrize("livello", [OFF, "boh", None])
def test_gestore_spento_scrive_solo_il_registro(store, livello):
    with pytest.raises(Denied):
        authorize(store, GateDelGestore(livello), Actor("gestore"), "sessioni_controllo", "R1")
    assert righe(store)[-1]["outcome"] == "rifiutato"


@pytest.mark.parametrize("chiave", ["ambienti_elimina", "sessioni_input", "gestore_controllo"])
def test_gestore_mai_divieti_fissi(store, chiave):
    gate = GateDelGestore(ON)
    with pytest.raises(Denied):
        authorize(store, gate, Actor("gestore"), chiave, "x")
    assert gate.letti == []


def test_gestore_segreti_al_massimo_proposta(store):
    with pytest.raises(ProposalRequired):
        authorize(store, GateDelGestore(ON), Actor("gestore"), "ambienti_segreti", "ripresa")


def test_gestore_fermo_col_freno_o_in_pausa(store):
    with pytest.raises(Denied):
        authorize(
            store, GateDelGestore(ON, freno=True), Actor("gestore"), "sessioni_controllo", "R5"
        )
    fermo = GateDelGestore(ON, fermi=(permissions.MANAGER_AGENT_ID,))
    with pytest.raises(Denied):
        authorize(store, fermo, Actor("gestore"), "sessioni_controllo", "R5")
    assert fermo.letti == []
    # senza pausa per agente collegata (None) il gestore procede
    authorize(store, GateDelGestore(ON, fermi=None), Actor("gestore"), "sessioni_controllo", "R1")


def test_gestore_col_gate_vero_non_chiede_mai(store):
    store.set_setting("cap.sessioni_controllo", ASK)
    store.set_setting("agent_permessi." + permissions.MANAGER_AGENT_ID, {"sessioni_controllo": ON})
    gate = GateRegistrato(store)
    with pytest.raises(ProposalRequired):
        authorize(store, gate, Actor("gestore"), "sessioni_controllo", "R5")
    assert gate.controlli == [] and gate.domande == 0


# --- registro ---------------------------------------------------------------------------


def test_ogni_azione_una_riga_firmata_e_catena_valida(store):
    _regia(store, "sessioni_lettura", ON)
    prima = len(righe(store))
    authorize(store, GateVietato(), Actor("capo"), "ambienti_gestione", "crea env-1")
    authorize(store, GateRegistrato(store), Actor("regia"), "sessioni_lettura", "elenco")
    authorize(store, GateDelGestore(ON), Actor("gestore"), "sessioni_controllo", "R1")
    with pytest.raises(Denied):
        authorize(store, GateDelGestore(OFF), Actor("gestore"), "sessioni_congela", "R2")
    nuove = righe(store)[prima:]
    assert len(nuove) == 4
    assert all(riga["mac"] for riga in nuove)
    assert store.ledger.verify()["ok"] is True
