"""Fusione semantica, livelli 3-5 (SPEC 005 §1, §4-9, §11; SPEC 002 §5.2-5.3; tappa S10a).

Solo dati finti, niente rete e niente processi: il runner dei controlli esegue in questo
processo piccole prove vere sul candidato materializzato.
"""

from __future__ import annotations

import dataclasses
from pathlib import Path

import pytest

from ryzhuk_os import weave_fusion as fusion
from ryzhuk_os import weave_fusion_gates as gates
from ryzhuk_os import weave_fusion_intent as intent
from ryzhuk_os.weave_fusion import ConflictClass, FusionProposal
from ryzhuk_os.weave_fusion_gates import Review
from ryzhuk_os.weave_fusion_intent import (
    FrozenSpec,
    Intent,
    MediationResult,
    Operation,
    Requirement,
    Strategy,
    VerdictState,
)
from ryzhuk_os.weave_live_verify import GateCommand

PATH = "src/booking.py"
BASE = b"""AUDIT = []


def create_booking(name):
    return {"name": name}
"""
# SPEC 005 §5: A valida il nome, B aggiunge l'audit, entrambi riscrivono la stessa funzione.
A = b"""AUDIT = []


def create_booking(name):
    if not name:
        raise ValueError("nome vuoto")
    return {"name": name}
"""
B = b"""AUDIT = []


def create_booking(name):
    AUDIT.append(name)
    return {"name": name}
"""
C = b"""AUDIT = []


def create_booking(name):
    if not name:
        raise ValueError("nome vuoto")
    AUDIT.append(name)
    return {"name": name}
"""


def _load(view: Path) -> dict:
    scope: dict = {}
    exec((view / PATH).read_text("utf-8"), scope)  # noqa: S102  codice finto scritto qui sopra
    return scope


def _rejected(scope):
    try:
        scope["create_booking"]("")
    except ValueError:
        return True
    return False


def _valid(scope):
    return scope["create_booking"]("Ada") == {"name": "Ada"}


def _audit(scope):
    scope["create_booking"]("Ada")
    return scope["AUDIT"] == ["Ada"]


def _no_side_effect(scope):
    _rejected(scope)
    return scope["AUDIT"] == []


BEHAVIOURS = {
    "test_empty_name": _rejected,
    "test_audit": _audit,
    "test_valid_booking": _valid,
    "test_no_side_effect_on_error": _no_side_effect,
    "regressione": _valid,
    "integrazione": _valid,
    "sicurezza": _valid,
}


def write_report(env, names, failed=()):
    """Il report junit che scriverebbe pytest, nel percorso dato dal gate."""
    cases = "".join(
        f'<testcase classname="t" name="{name}">'
        + ('<failure message="no"/>' if name in failed else "")
        + "</testcase>"
        for name in names
    )
    body = f'<testsuites><testsuite name="pytest" tests="{len(names)}">{cases}</testsuite></testsuites>'
    Path(env["WEAVE_JUNIT_XML"]).write_text(body, "utf-8")


def runner(argv, cwd, env, timeout):
    ok = BEHAVIOURS[argv[0]](_load(cwd))
    write_report(env, [argv[0]], failed=() if ok else (argv[0],))
    return (0 if ok else 1), f"{argv[0]}: {ok}"


def passing(argv, cwd, env, timeout):
    write_report(env, [argv[0]])
    return 0, "ok"


def check(name, kind="behaviour"):
    return gates.Check(name, kind, GateCommand(name, (name,)))


CHECKS = (
    check("test_empty_name"),
    check("test_audit"),
    check("test_valid_booking"),
    check("test_no_side_effect_on_error"),
    check("regressione", "regression"),
)


def gate(checks=CHECKS, run=runner):
    return gates.FusionGate(checks, runner=run, runner_identity="gateway", sandbox_profile="vista")


SPEC = FrozenSpec(
    "BOOK",
    (
        Requirement("BOOK-R10", ("test_empty_name", "test_no_side_effect_on_error")),
        Requirement("BOOK-R11", ("test_audit",)),
        Requirement("BOOK-R01", ("test_valid_booking",)),
    ),
    preserved=("BOOK-R01",),
)


def claim(author, requirement, snapshot, path, data, symbol="create_booking", spec=SPEC, **extra):
    operation = Operation(
        path,
        "replace_symbol",
        symbol,
        fingerprint=intent.fingerprint(path, snapshot[path], symbol),
        payload_hash=intent.blob_hash(data),
    )
    return Intent(
        author, (requirement,), (operation,), intent.revision(snapshot), spec.digest, **extra
    )


def side(author, requirement, data, snapshot=None, path=PATH, spec=SPEC, **extra):
    snapshot = snapshot or {PATH: BASE}
    proposal = FusionProposal(author, {path: data}, ("src",))
    return proposal, claim(author, requirement, snapshot, path, data, spec=spec, **extra)


def mediator_returning(data, name="mediatore", matrix=None):
    calls = []

    def mediate(request):
        calls.append(request)
        table = matrix
        if table is None:
            table = {r.req_id: r.tests for r in request.requirements}
        return MediationResult(name, {PATH: data}, table)

    mediate.calls = calls
    return mediate


def booking(mediator=None, spec=SPEC, a=A, b=B):
    snapshot = {PATH: BASE}
    return snapshot, intent.compose(
        snapshot,
        side("claude", "BOOK-R10", a, spec=spec),
        side("gpt", "BOOK-R11", b, spec=spec),
        spec,
        mediator=mediator or mediator_returning(C),
    )


def verify(snapshot, composition, checks=CHECKS, spec=SPEC, run=runner, head=None, **extra):
    current = head or (lambda: intent.revision(snapshot))
    # il gate chiede sempre un revisore indipendente: i test che non lo provano lo danno
    extra.setdefault("review", Review("revisore", composition.candidate_revision, "APPROVE"))
    return gate(checks, run).verify(composition, snapshot, spec, head=current, **extra)


# --- §5, l'esempio completo ----------------------------------------------------------


def test_esempio_completo_stessa_funzione_candidato_c_verificato():
    snapshot, composition = booking()
    assert composition.state is VerdictState.CANDIDATE  # non ancora verificato
    assert composition.strategy is Strategy.MEDIATED
    assert ConflictClass.SYMBOL_OVERLAP in composition.conflicts
    assert composition.candidate == {PATH: C}  # FUS-03: C separato da A e B
    assert composition.tickets and composition.tickets[0].path == PATH
    verdict = verify(snapshot, composition)
    assert verdict.state is VerdictState.VERIFIED_BY_GATES
    assert verdict.proven_correct is False  # §9
    ran = {receipt.name for receipt in verdict.receipts}
    assert {"test_empty_name", "test_audit", "test_valid_booking"} <= ran
    assert "test_no_side_effect_on_error" in ran
    assert all(receipt.complete and receipt.exit_status == 0 for receipt in verdict.receipts)
    assert {r.candidate_revision for r in verdict.receipts} == {composition.candidate_revision}
    assert snapshot == {PATH: BASE}  # A, B e la base restano com'erano


def test_il_revisore_incerto_lascia_in_attesa():
    snapshot, composition = booking()
    review = Review("revisore", composition.candidate_revision, "UNCLEAR", "audit sui rifiuti?")
    verdict = verify(snapshot, composition, review=review)
    assert verdict.state is VerdictState.HOLD and "audit sui rifiuti?" in verdict.reason


def test_senza_mediatore_la_stessa_funzione_resta_ticket():
    snapshot = {PATH: BASE}
    composition = intent.compose(
        snapshot, side("claude", "BOOK-R10", A), side("gpt", "BOOK-R11", B), SPEC
    )
    assert composition.state is VerdictState.HOLD and not composition.candidate
    assert composition.tickets


@pytest.mark.parametrize("proposed", [A, B, BASE])
def test_il_mediatore_non_puo_scegliere_una_delle_due(proposed):
    _s, composition = booking(mediator_returning(proposed))
    assert composition.state is VerdictState.HOLD and not composition.candidate


@pytest.mark.parametrize(
    "result",
    [
        mediator_returning(C + b"\n\ndef extra():\n    return 1\n"),  # simbolo mai chiesto
        mediator_returning(C, matrix={"BOOK-R10": ("test_empty_name",)}),  # matrice a meta'
        mediator_returning(C, matrix={}),
        mediator_returning(b"def create_booking(:\n"),
        mediator_returning(b"AUDIT = []\n"),  # la funzione sparisce
    ],
)
def test_il_candidato_mediato_sbagliato_si_scarta(result):
    _s, composition = booking(result)
    assert composition.state is VerdictState.HOLD and not composition.candidate


def test_un_mediatore_che_va_in_errore_lascia_il_ticket_senza_nomi_di_eccezioni():
    def broken(_request):
        raise RuntimeError("boom")

    _s, composition = booking(broken)
    assert composition.state is VerdictState.HOLD and composition.tickets
    assert "RuntimeError" not in composition.reason


# --- §9: nessun VERIFIED senza test ---------------------------------------------------


def test_senza_nessun_controllo_non_si_verifica():
    snapshot, composition = booking()
    verdict = verify(snapshot, composition, checks=())
    assert verdict.state is VerdictState.HOLD and verdict.missing


@pytest.mark.parametrize("removed", [check.name for check in CHECKS])
def test_se_manca_un_test_richiesto_non_si_verifica(removed):
    snapshot, composition = booking()
    verdict = verify(snapshot, composition, checks=[c for c in CHECKS if c.name != removed])
    assert verdict.state is VerdictState.HOLD


def test_un_requisito_senza_test_non_si_verifica():
    spec = FrozenSpec("BOOK", (Requirement("BOOK-R10", ()), Requirement("BOOK-R11", ())))
    snapshot, composition = booking(spec=spec)
    verdict = verify(snapshot, composition, spec=spec)
    assert verdict.state is not VerdictState.VERIFIED_BY_GATES


def test_il_verdetto_verificato_non_si_costruisce_a_mano():
    snapshot, composition = booking()
    with pytest.raises(gates.FusionGateError):
        gates.Verdict(VerdictState.VERIFIED_BY_GATES, composition.candidate_revision)
    good = verify(snapshot, composition)
    with pytest.raises(gates.FusionGateError):
        dataclasses.replace(good, receipts=())
    with pytest.raises(gates.FusionGateError):
        dataclasses.replace(good, receipts=good.receipts[:1])
    failed = dataclasses.replace(good.receipts[0], exit_status=1)
    with pytest.raises(gates.FusionGateError):
        dataclasses.replace(good, receipts=(failed, *good.receipts[1:]))
    partial = dataclasses.replace(good.receipts[0], sandbox_profile="")
    with pytest.raises(gates.FusionGateError):
        dataclasses.replace(good, receipts=(partial, *good.receipts[1:]))


def test_gate_senza_identita_del_runner_non_autorizza():
    snapshot, composition = booking()
    anonymous = gates.FusionGate(CHECKS, runner=runner, runner_identity="", sandbox_profile="v")
    verdict = anonymous.verify(composition, snapshot, SPEC, head=lambda: composition.base_revision)
    assert verdict.state is VerdictState.HOLD


def test_fus_07_un_test_fallito_batte_il_revisore_che_approva():
    snapshot, composition = booking(mediator_returning(C.replace(b"AUDIT.append(name)", b"pass")))
    review = Review("revisore", composition.candidate_revision, "APPROVE")
    verdict = verify(snapshot, composition, review=review)
    assert verdict.state is VerdictState.REJECTED and "test_audit" in verdict.reason


def test_un_controllo_che_esplode_resta_su_quel_controllo():
    def flaky(argv, cwd, env, timeout):
        if argv[0] == "test_audit":
            raise OSError("disco")
        return runner(argv, cwd, env, timeout)

    snapshot, composition = booking()
    verdict = verify(snapshot, composition, run=flaky)
    assert verdict.state is VerdictState.REJECTED
    assert len(verdict.receipts) == len(CHECKS) + 1  # gli altri girano comunque, piu' il parse
    assert "OSError" not in verdict.reason


def test_una_composizione_in_attesa_non_si_verifica():
    snapshot = {PATH: BASE}
    held = intent.compose(snapshot, side("claude", "BOOK-R10", A), side("gpt", "BOOK-R11", B), SPEC)
    assert verify(snapshot, held).state is VerdictState.HOLD


def test_il_candidato_ritoccato_dopo_la_composizione_non_si_verifica():
    snapshot, composition = booking()
    tampered = dataclasses.replace(composition, candidate={PATH: B})
    assert verify(snapshot, tampered).state is VerdictState.STALE


# --- FUS-08 / FUS-09 / §8: invalidazioni ----------------------------------------------


def test_fus_08_head_cambiata_durante_i_test():
    snapshot, composition = booking()
    heads = iter([composition.base_revision, "sha256:altra"])
    verdict = verify(snapshot, composition, head=lambda: next(heads))
    assert verdict.state is VerdictState.STALE
    assert all(r.invalid_for_head == "sha256:altra" for r in verdict.receipts)


def test_fus_08_head_cambiata_prima_del_commit_le_prove_restano():
    snapshot, composition = booking()
    good = verify(snapshot, composition)
    assert gates.recheck(good, composition.base_revision, SPEC.digest) is good
    stale = gates.recheck(good, "sha256:altra", SPEC.digest)
    assert stale.state is VerdictState.STALE and len(stale.receipts) == len(good.receipts)
    assert stale.receipts[0].valid_for_revision == composition.candidate_revision
    assert stale.receipts[0].invalid_for_head == "sha256:altra"


def test_fus_09_la_spec_nuova_rende_obsoleta_la_decisione_del_mediatore():
    snapshot, composition = booking()
    newer = FrozenSpec("BOOK", SPEC.requirements + (Requirement("BOOK-R12", ("test_audit",)),))
    assert verify(snapshot, composition, spec=newer).state is VerdictState.STALE
    good = verify(snapshot, composition)
    assert gates.recheck(good, composition.base_revision, newer.digest).state is VerdictState.STALE
    old = intent.compose(snapshot, side("claude", "BOOK-R10", A), side("gpt", "BOOK-R11", B), newer)
    assert old.state is VerdictState.STALE and ConflictClass.STALE_PROOF in old.conflicts


# --- FUS-04 e SPEC 002 §5.3: requisiti incompatibili ----------------------------------

PIN = b"""def apri(pin):
    return bool(pin)
"""


def test_fus_04_contraddizione_blocca_anche_se_il_codice_compila():
    spec = FrozenSpec(
        "PIN",
        (
            Requirement("PIN-OFF", ("t",), forbids=("pin_obbligatorio",)),
            Requirement("PIN-ON", ("t",), requires=("pin_obbligatorio",)),
        ),
    )
    snapshot = {"src/pin.py": PIN}
    mediate = mediator_returning(C)
    sides = [
        (
            FusionProposal(who, {"src/pin.py": data}, ("src",)),
            claim(who, req, snapshot, "src/pin.py", data, symbol="apri", spec=spec),
        )
        for who, req, data in (
            ("claude", "PIN-OFF", PIN.replace(b"bool(pin)", b"True")),
            ("gpt", "PIN-ON", PIN.replace(b"bool(pin)", b"len(pin) == 4")),
        )
    ]
    composition = intent.compose(snapshot, *sides, spec, mediator=mediate)
    assert composition.state is VerdictState.HOLD
    assert composition.strategy is Strategy.OWNER_DECISION
    assert ConflictClass.INVARIANT_CONFLICT in composition.conflicts
    assert not composition.candidate and not mediate.calls


# --- SPEC 002 §5.2: compatibili (controllo di accesso + audit) ------------------------


def test_stessa_funzione_compatibile_ma_sensibile_chiede_un_revisore_indipendente():
    path = "src/auth.py"
    base = b"def entra(utente):\n    return utente\n"
    snapshot = {path: base}
    spec = FrozenSpec("AC", (Requirement("AC-1", ("t_auth",)), Requirement("AC-2", ("t_audit",))))
    merged = b"def entra(utente):\n    assert utente\n    print_audit = utente\n    return utente\n"
    sides = [
        (
            FusionProposal(who, {path: data}, ("src",)),
            claim(who, req, snapshot, path, data, symbol="entra", spec=spec),
        )
        for who, req, data in (
            ("claude", "AC-1", b"def entra(utente):\n    assert utente\n    return utente\n"),
            ("gpt", "AC-2", b"def entra(utente):\n    a = utente\n    return utente\n"),
        )
    ]

    def mediate(request):
        return MediationResult(
            "mediatore", {path: merged}, {"AC-1": ("t_auth",), "AC-2": ("t_audit",)}
        )

    composition = intent.compose(snapshot, *sides, spec, mediator=mediate)
    assert composition.state is VerdictState.CANDIDATE and composition.needs_review
    checks = (
        check("t_auth"),
        check("t_audit"),
        check("regressione", "regression"),
        check("sicurezza", "security"),
    )

    def ok(argv, cwd, env, timeout):
        return passing(argv, cwd, env, timeout)

    def run(review):
        return verify(snapshot, composition, checks=checks, spec=spec, run=ok, review=review)

    revision = composition.candidate_revision
    assert run(None).state is VerdictState.HOLD  # FUS-10
    for who in ("claude", "mediatore"):
        assert run(Review(who, revision, "APPROVE")).state is VerdictState.HOLD
    assert run(Review("revisore", "sha256:vecchia", "APPROVE")).state is VerdictState.HOLD
    assert run(Review("revisore", revision, "REJECT")).state is VerdictState.REJECTED
    assert run(Review("revisore", revision, "boh")).state is VerdictState.HOLD
    assert run(Review("revisore", revision, "APPROVE")).state is VerdictState.VERIFIED_BY_GATES


def test_sensibile_dal_mediatore_che_e_anche_autore_si_scarta():
    path = "src/auth.py"
    base = b"def entra(u):\n    return u\n"
    snapshot = {path: base}
    sides = [
        (
            FusionProposal(who, {path: data}, ("src",)),
            claim(who, req, snapshot, path, data, symbol="entra"),
        )
        for who, req, data in (
            ("claude", "BOOK-R10", b"def entra(u):\n    assert u\n    return u\n"),
            ("gpt", "BOOK-R11", b"def entra(u):\n    a = u\n    return u\n"),
        )
    ]

    def mediate(request):
        return MediationResult(
            "gpt",
            {path: b"def entra(u):\n    assert u\n    a = u\n    return u\n"},
            {r.req_id: r.tests for r in request.requirements},
        )

    composition = intent.compose(snapshot, *sides, SPEC, mediator=mediate)
    assert composition.state is VerdictState.HOLD and not composition.candidate


# --- §4: le dichiarazioni non sono fidate ---------------------------------------------

DUE = b"def uno():\n    return 1\n\n\ndef due():\n    return 2\n"
DUE_SPEC = FrozenSpec("D", (Requirement("D-1", ("t1",)), Requirement("D-2", ("t2",))))


def two_sides(a_files, b_files, snapshot, a_ops, b_ops, declared=("src",)):
    out = []
    for who, req, files, ops in (("a", "D-1", a_files, a_ops), ("b", "D-2", b_files, b_ops)):
        operations = tuple(
            Operation(
                path,
                "replace_symbol",
                symbol,
                fingerprint=intent.fingerprint(path, snapshot[path], symbol),
            )
            for path, symbol in ops
        )
        claimed = Intent(who, (req,), operations, intent.revision(snapshot), DUE_SPEC.digest)
        out.append((FusionProposal(who, files, declared), claimed))
    return out


def due(a=None, b=None, extra=None, a_ops=None, b_ops=None):
    snapshot = {"src/m.py": DUE, **(extra or {})}
    sides = two_sides(
        a or {"src/m.py": DUE.replace(b"return 1", b"return 11")},
        b or {"src/m.py": DUE.replace(b"return 2", b"return 22")},
        snapshot,
        a_ops or [("src/m.py", "uno")],
        b_ops or [("src/m.py", "due")],
    )
    return snapshot, intent.compose(snapshot, *sides, DUE_SPEC)


def test_simboli_distinti_candidato_automatico_e_deterministico():
    snapshot = {"src/m.py": DUE}
    sides = two_sides(
        {"src/m.py": DUE.replace(b"return 1", b"return 11")},
        {"src/m.py": DUE.replace(b"return 2", b"return 22")},
        snapshot,
        [("src/m.py", "uno")],
        [("src/m.py", "due")],
    )
    first = intent.compose(snapshot, *sides, DUE_SPEC)
    second = intent.compose(snapshot, sides[1], sides[0], DUE_SPEC)
    assert first.strategy is Strategy.AUTOMATIC and first.state is VerdictState.CANDIDATE
    assert first.candidate == second.candidate
    assert first.candidate_revision == second.candidate_revision
    assert first.invalidation == "targeted"


def test_tocca_piu_di_quanto_dichiara_si_rifiuta():
    both = DUE.replace(b"return 1", b"return 11").replace(b"return 2", b"return 9")
    _s, composition = due(a={"src/m.py": both})
    assert composition.state is VerdictState.REJECTED and "due" in composition.reason


@pytest.mark.parametrize(
    "change",
    [
        {"fingerprint": "sha256:falsa"},
        {"fingerprint": ""},
        {"op": "inventata"},
        {"payload_hash": "sha256:altro"},
    ],
)
def test_operazione_falsa_si_rifiuta(change):
    snapshot = {PATH: BASE}
    proposal, claimed = side("claude", "BOOK-R10", A)
    operation = dataclasses.replace(claimed.operations[0], **change)
    claimed = dataclasses.replace(claimed, operations=(operation,))
    composition = intent.compose(snapshot, (proposal, claimed), side("gpt", "BOOK-R11", B), SPEC)
    assert composition.state is VerdictState.REJECTED


@pytest.mark.parametrize(
    "change",
    [
        {"author": ""},
        {"requirement_ids": ()},
        {"requirement_ids": ("INVENTATO",)},
        {"operations": ()},
        {"base_revision": ""},
    ],
)
def test_intento_vuoto_o_inventato_non_rompe_e_non_passa(change):
    snapshot = {PATH: BASE}
    proposal, claimed = side("claude", "BOOK-R10", A)
    claimed = dataclasses.replace(claimed, **change)
    composition = intent.compose(snapshot, (proposal, claimed), side("gpt", "BOOK-R11", B), SPEC)
    assert composition.state in (VerdictState.REJECTED, VerdictState.STALE)
    assert not composition.candidate


def test_proposte_vuote_non_rompono():
    empty = Intent("a", ("D-1",), (), intent.revision({}), DUE_SPEC.digest)
    composition = intent.compose(
        {},
        (FusionProposal("a", {}, ()), empty),
        (FusionProposal("b", {}, ()), dataclasses.replace(empty, author="b")),
        DUE_SPEC,
    )
    assert composition.state is not VerdictState.CANDIDATE and not composition.candidate


# --- Percorsi (revisione #33) e protezioni --------------------------------------------


def test_percorsi_dichiarati_senza_casefold():
    assert fusion.path_is_declared("src/m.py", ("src",))
    assert not fusion.path_is_declared("SRC/m.py", ("src",))
    assert not fusion.path_is_declared("src/M.py", ("src/m.py",))


def test_un_percorso_che_cambia_solo_le_maiuscole_del_file_esistente_si_rifiuta():
    new = DUE.replace(b"return 1", b"return 11")
    _s, composition = due(a={"src/M.py": new}, a_ops=[("src/m.py", "uno")])
    assert composition.state is VerdictState.REJECTED and not composition.candidate


@pytest.mark.parametrize("path", ["src/permissions.py", "src/.git/config", "src/.env"])
def test_file_protetti_mai_in_fusione(path):
    _s, composition = due(a={path: b"x = 1\n"})
    assert composition.state is VerdictState.REJECTED


def test_controllo_dei_permessi_serve_l_ok_del_proprietario():
    path = "src/permessi_utente.py"
    snapshot = {path: DUE}
    sides = two_sides(
        {path: DUE.replace(b"return 1", b"return 11")},
        {path: DUE.replace(b"return 2", b"return 22")},
        snapshot,
        [(path, "uno")],
        [(path, "due")],
    )
    composition = intent.compose(snapshot, *sides, DUE_SPEC)
    assert composition.needs_owner and composition.needs_review
    assert ConflictClass.POLICY_CONFLICT in composition.conflicts
    checks = (
        check("t1"),
        check("t2"),
        check("regressione", "regression"),
        check("sicurezza", "security"),
    )
    review = Review("revisore", composition.candidate_revision, "APPROVE")

    def run(owner):
        return verify(
            snapshot,
            composition,
            checks=checks,
            spec=DUE_SPEC,
            run=passing,
            review=review,
            owner_approval=owner,
        )

    assert run(None).state is VerdictState.HOLD
    assert run(lambda rev: False).state is VerdictState.HOLD
    assert run(lambda rev: "si").state is VerdictState.HOLD
    assert run(lambda rev: True).state is VerdictState.VERIFIED_BY_GATES


def test_cambiare_un_test_esistente_chiede_la_revisione():
    test = b"def test_uno():\n    assert True\n"
    changed = b"def test_uno():\n    pass\n"
    _s, composition = due(
        a={"src/test_m.py": changed},
        extra={"src/test_m.py": test},
        a_ops=[("src/test_m.py", "test_uno")],
    )
    assert composition.needs_review


# --- FUS-05, FUS-11, strategia sequenziale --------------------------------------------


def test_fus_05_senza_parser_si_va_in_serie():
    base = {"src/c.toml": b"a = 1\nb = 2\n"}
    _s, composition = due(
        a={"src/c.toml": b"a = 3\nb = 2\n"},
        b={"src/c.toml": b"a = 1\nb = 4\n"},
        extra=base,
        a_ops=[("src/c.toml", "")],
        b_ops=[("src/c.toml", "")],
    )
    assert composition.state is VerdictState.SERIAL and not composition.candidate
    assert composition.strategy is Strategy.SEQUENTIAL and composition.order == ("a", "b")


def test_fus_11_due_migrazioni_non_si_uniscono_da_sole():
    snapshot = {"src/m.py": DUE}
    sides = []
    for who, req, name in (("a", "D-1", "1.sql"), ("b", "D-2", "2.sql")):
        path = f"src/migrations/{name}"
        operation = Operation(path, "edit_config")
        claimed = Intent(who, (req,), (operation,), intent.revision(snapshot), DUE_SPEC.digest)
        sides.append((FusionProposal(who, {path: b"select 1;\n"}, ("src",)), claimed))
    composition = intent.compose(snapshot, *sides, DUE_SPEC, mediator=mediator_returning(C))
    assert composition.state is VerdictState.HOLD and not composition.candidate
    assert ConflictClass.SCHEMA_CONFLICT in composition.conflicts
    assert composition.strategy is Strategy.SEQUENTIAL and composition.invalidation == "project"


# --- Livello 3: dipendenze ------------------------------------------------------------

CALLER = b"from m import uno\n\n\ndef usa():\n    return uno()\n"


def test_firma_cambiata_e_chiamante_non_aggiornato():
    new = DUE.replace(b"def uno():", b"def uno(x):")
    _s, composition = due(a={"src/m.py": new}, extra={"src/c.py": CALLER})
    assert composition.state is VerdictState.HOLD and not composition.candidate
    assert ConflictClass.INTERFACE_DRIFT in composition.conflicts
    assert "src/c.py" in composition.reason


def test_firma_compatibile_chiede_i_test_di_integrazione():
    new = DUE.replace(b"def uno():", b"def uno(x=0):")
    snapshot, composition = due(a={"src/m.py": new}, extra={"src/c.py": CALLER})
    assert composition.state is VerdictState.CANDIDATE
    assert composition.public_api_changed == ("src/m.py::uno",)
    assert composition.invalidation == "callers"
    checks = (check("t1"), check("t2"), check("regressione", "regression"))

    def run(extra):
        return verify(
            snapshot,
            composition,
            checks=checks + extra,
            spec=DUE_SPEC,
            run=passing,
        )

    assert run(()).state is VerdictState.HOLD
    assert run((check("integrazione", "integration"),)).state is VerdictState.VERIFIED_BY_GATES


def test_l_altra_proposta_usa_la_funzione_che_cambia_firma():
    new_a = DUE.replace(b"def uno():", b"def uno(x):")
    new_b = DUE.replace(b"return 2", b"return uno()")
    _s, composition = due(a={"src/m.py": new_a}, b={"src/m.py": new_b})
    assert ConflictClass.INTERFACE_DRIFT in composition.conflicts and not composition.candidate


def test_funzione_cancellata_ma_ancora_chiamata():
    new = b"def due():\n    return 2\n"
    _s, composition = due(a={"src/m.py": new}, extra={"src/c.py": CALLER})
    assert ConflictClass.INTERFACE_DRIFT in composition.conflicts


def test_import_tolto_da_una_parte_e_usato_dall_altra():
    base = b"import os\n\n\ndef uno():\n    return 1\n\n\ndef due():\n    return 2\n"
    snapshot = {"src/m.py": base}
    sides = two_sides(
        {"src/m.py": base.replace(b"import os\n", b"")},
        {"src/m.py": base.replace(b"return 2", b"return os.sep")},
        snapshot,
        [("src/m.py", "")],
        [("src/m.py", "due")],
    )
    composition = intent.compose(snapshot, *sides, DUE_SPEC)
    assert ConflictClass.INTERFACE_DRIFT in composition.conflicts and "os" in composition.reason


# --- §7: ricevuta ----------------------------------------------------------------------


def test_la_ricevuta_ha_tutti_i_campi_dello_spec():
    snapshot, composition = booking()
    receipt = verify(snapshot, composition).receipts[1].to_dict()
    for field in (
        "candidate_revision",
        "tool_digest",
        "test_suite_digest",
        "exit_status",
        "observed_outputs_hash",
        "runner_identity",
        "started_at",
        "finished_at",
        "sandbox_profile",
        "logs_ref",
    ):
        assert receipt[field] not in ("", None)
    verdict = verify(snapshot, composition).to_dict()
    assert verdict["state"] == "VERIFIED_BY_GATES" and verdict["proven_correct"] is False
    assert composition.to_dict()["candidate_revision"] == composition.candidate_revision


def test_fus_12_il_candidato_malevolo_gira_solo_nella_vista(tmp_path, monkeypatch):
    seen = []

    def spy(argv, cwd, env, timeout):
        seen.append((cwd, env))
        return runner(argv, cwd, env, timeout)

    monkeypatch.setenv("FINTA_CHIAVE_API", "x")
    snapshot, composition = booking()
    verify(snapshot, composition, run=spy)
    assert seen and all("FINTA_CHIAVE_API" not in env for _cwd, env in seen)
    assert all(not cwd.exists() for cwd, _env in seen)


# --- Buchi trovati nell'autorevisione --------------------------------------------------


def test_firma_cambiata_solo_dal_mediatore_con_un_chiamante():
    caller = b"from booking import create_booking\n\n\ndef usa():\n    return create_booking('a')\n"
    snapshot = {PATH: BASE, "src/c.py": caller}
    composition = intent.compose(
        snapshot,
        side("claude", "BOOK-R10", A, snapshot=snapshot),
        side("gpt", "BOOK-R11", B, snapshot=snapshot),
        SPEC,
        mediator=mediator_returning(C.replace(b"(name):", b"(name, who):")),
    )
    assert ConflictClass.INTERFACE_DRIFT in composition.conflicts and not composition.candidate


@pytest.mark.parametrize("path", ["src/conftest.py", "src/pytest.ini"])
def test_la_configurazione_nuova_dei_test_chiede_la_revisione(path):
    snapshot = {"src/m.py": DUE}
    sides = two_sides(
        {path: b"x = 1\n"},
        {"src/m.py": DUE.replace(b"return 2", b"return 22")},
        snapshot,
        [],
        [("src/m.py", "due")],
    )
    claimed = dataclasses.replace(sides[0][1], operations=(Operation(path, "edit_config"),))
    composition = intent.compose(snapshot, (sides[0][0], claimed), sides[1], DUE_SPEC)
    assert composition.needs_review


def test_metodo_statico_con_un_argomento_in_piu():
    base = (
        b"class C:\n    @staticmethod\n    def m(a):\n        return a\n\n\n"
        b"def due():\n    return 2\n"
    )
    caller = b"from m import C\n\n\ndef usa():\n    return C.m(1)\n"
    snapshot = {"src/m.py": base, "src/c.py": caller}
    sides = two_sides(
        {"src/m.py": base.replace(b"def m(a):", b"def m(a, b):")},
        {"src/m.py": base.replace(b"return 2", b"return 22")},
        snapshot,
        [("src/m.py", "C.m")],
        [("src/m.py", "due")],
    )
    composition = intent.compose(snapshot, *sides, DUE_SPEC)
    assert ConflictClass.INTERFACE_DRIFT in composition.conflicts


@pytest.mark.parametrize("imported", [True, False])
def test_costante_tolta_ma_ancora_usata(imported):
    base = b"LIMITE = 3\n\n\ndef uno():\n    return 1\n\n\ndef due():\n    return 2\n"
    snapshot = {"src/m.py": base}
    new_b = base.replace(b"return 2", b"return LIMITE")
    if imported:
        snapshot["src/c.py"] = b"from m import LIMITE\n\n\ndef usa():\n    return LIMITE\n"
        new_b = base.replace(b"return 2", b"return 22")
    sides = two_sides(
        {"src/m.py": base.replace(b"LIMITE = 3\n", b"")},
        {"src/m.py": new_b},
        snapshot,
        [("src/m.py", "LIMITE")],
        [("src/m.py", "due")],
    )
    composition = intent.compose(snapshot, *sides, DUE_SPEC)
    assert ConflictClass.INTERFACE_DRIFT in composition.conflicts and "LIMITE" in composition.reason


def test_composizione_senza_requisiti_non_si_verifica():
    spec = FrozenSpec("BOOK", SPEC.requirements)
    snapshot, composition = booking(spec=spec)
    bare = dataclasses.replace(composition, requirement_ids=())
    assert verify(snapshot, bare, spec=spec).state is VerdictState.HOLD


@pytest.mark.parametrize("answer", [None, "testo", MediationResult("m", {PATH: "str"}, {})])
def test_il_mediatore_che_risponde_male_non_rompe(answer):
    _s, composition = booking(lambda request: answer)
    assert composition.state is VerdictState.HOLD and not composition.candidate


def test_l_approvazione_che_va_in_errore_non_approva():
    path = "src/permessi_utente.py"
    snapshot = {path: DUE}
    sides = two_sides(
        {path: DUE.replace(b"return 1", b"return 11")},
        {path: DUE.replace(b"return 2", b"return 22")},
        snapshot,
        [(path, "uno")],
        [(path, "due")],
    )
    composition = intent.compose(snapshot, *sides, DUE_SPEC)
    checks = (
        check("t1"),
        check("t2"),
        check("regressione", "regression"),
        check("sicurezza", "security"),
    )

    def broken(_revision):
        raise KeyError("gate")

    verdict = verify(
        snapshot,
        composition,
        checks=checks,
        spec=DUE_SPEC,
        run=passing,
        review=Review("revisore", composition.candidate_revision, "APPROVE"),
        owner_approval=broken,
    )
    assert verdict.state is VerdictState.HOLD
