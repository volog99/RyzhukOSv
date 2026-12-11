"""Correzioni dei 5 difetti MED della revisione di S10a (PR #80).

Un solo gruppo di prove lancia pytest davvero (in una cartella temporanea, senza rete):
serve a mostrare che `os._exit(0)` non porta piu' a VERIFIED.
"""

from __future__ import annotations

import dataclasses
import sys

import pytest

from ryzhuk_os import weave_fusion_gates as gates
from ryzhuk_os import weave_fusion_intent as intent
from ryzhuk_os.weave_fusion import ConflictClass, FusionProposal, outside_symbols
from ryzhuk_os.weave_fusion_deps import analyze
from ryzhuk_os.weave_fusion_gates import Review
from ryzhuk_os.weave_fusion_intent import (
    FrozenSpec,
    Intent,
    Operation,
    Requirement,
    VerdictState,
)
from ryzhuk_os.weave_live_verify import GateCommand
from tests.test_weave_fusion import needs_js
from tests.test_weave_fusion_intent import (
    CHECKS,
    PATH,
    SPEC,
    booking,
    check,
    claim,
    passing,
    runner,
    side,
    verify,
    write_report,
)

# --- 1. la ricevuta prova che ogni test richiesto e' passato ---------------------------

BOOKING = b"""import os


def create_booking(name):
    return {"name": name}


def due():
    return 2
"""
TEST_BOOKING = b"""from booking import create_booking


def test_valid_booking():
    assert create_booking("Ada") == {"name": "Ada"}
"""
EXIT_SPEC = FrozenSpec(
    "X", (Requirement("R1", ("test_valid_booking",)), Requirement("R2", ("test_valid_booking",)))
)


def _whole(path, snapshot, data, op="add_symbol"):
    return Operation(
        path, op, "", intent.fingerprint(path, snapshot.get(path)), intent.blob_hash(data)
    )


def _exit_case(attack: bool):
    snapshot = {"src/booking.py": BOOKING, "src/test_booking.py": TEST_BOOKING}
    rev = intent.revision(snapshot)
    new_booking = BOOKING
    files_a: dict = {}
    ops_a = []
    if attack:
        new_booking = BOOKING.replace(b'return {"name": name}', b"os._exit(0)")
        files_a["src/test_aaa.py"] = b"import os\n\nos._exit(0)\n"
        ops_a.append(_whole("src/test_aaa.py", snapshot, files_a["src/test_aaa.py"]))
    else:
        new_booking = BOOKING.replace(b'return {"name": name}', b'return {"name": name or "x"}')
    files_a["src/booking.py"] = new_booking
    ops_a.append(
        Operation(
            "src/booking.py",
            "replace_symbol",
            "create_booking",
            intent.fingerprint("src/booking.py", BOOKING, "create_booking"),
        )
    )
    files_b = {"src/booking.py": BOOKING.replace(b"return 2", b"return 22")}
    ops_b = (
        Operation(
            "src/booking.py",
            "replace_symbol",
            "due",
            intent.fingerprint("src/booking.py", BOOKING, "due"),
        ),
    )
    side_a = (
        FusionProposal("a", files_a, ("src",)),
        Intent("a", ("R1",), tuple(ops_a), rev, EXIT_SPEC.digest),
    )
    side_b = (
        FusionProposal("b", files_b, ("src",)),
        Intent("b", ("R2",), ops_b, rev, EXIT_SPEC.digest),
    )
    return snapshot, intent.compose(snapshot, side_a, side_b, EXIT_SPEC)


@pytest.mark.parametrize("attack", [True, False])
def test_os_exit_nel_test_nuovo_e_nel_sorgente_non_verifica(attack):
    snapshot, composition = _exit_case(attack)
    assert composition.state is VerdictState.CANDIDATE
    argv = (
        sys.executable,
        "-m",
        "pytest",
        "-q",
        "-p",
        "no:cacheprovider",
        "--junitxml={junit}",
        "src",
    )
    command = GateCommand("pytest", argv, timeout=120)
    checks = [
        gates.Check("test_valid_booking", "behaviour", command),
        gates.Check("regressione", "regression", command),
        gates.Check("sicurezza", "security", command),
    ]
    gate = gates.FusionGate(checks, runner_identity="gateway", sandbox_profile="vista")
    verdict = gate.verify(
        composition,
        snapshot,
        EXIT_SPEC,
        head=lambda: intent.revision(snapshot),
        review=Review("revisore", composition.candidate_revision, "APPROVE"),
    )
    if attack:
        assert verdict.state is VerdictState.HOLD and "report" in verdict.reason.lower()
    else:
        assert verdict.state is VerdictState.VERIFIED_BY_GATES, verdict.reason
        assert all(r.report_digest for r in verdict.receipts if r.name != "parse")


def _report_runner(write):
    def run(argv, cwd, env, timeout):
        write(env, argv[0])
        return 0, "ok"

    return run


@pytest.mark.parametrize(
    "write",
    [
        lambda env, name: None,  # nessun report: il processo e' uscito prima
        lambda env, name: write_report(env, [name], failed=(name,)),  # uscita 0 ma test fallito
        lambda env, name: write_report(env, ["altro_test"]),  # manca il test richiesto
        lambda env, name: open(env["WEAVE_JUNIT_XML"], "w").write("<testsuites><testsuite"),
        lambda env, name: open(env["WEAVE_JUNIT_XML"], "w").write(
            '<!DOCTYPE x [<!ENTITY a "b">]><testsuites/>'
        ),
        lambda env, name: open(env["WEAVE_JUNIT_XML"], "w").write(
            f'<testsuite tests="3"><testcase name="{name}"/></testsuite>'
        ),  # report tagliato: dichiara 3 test, ne contiene 1
        lambda env, name: open(env["WEAVE_JUNIT_XML"], "w").write(
            f'<testsuite tests="1"><testcase name="{name}"><skipped/></testcase></testsuite>'
        ),
    ],
)
def test_report_assente_o_incompleto_non_verifica(write):
    snapshot, composition = booking()
    verdict = verify(snapshot, composition, run=_report_runner(write))
    assert verdict.state is VerdictState.HOLD


def test_il_report_dentro_la_vista_non_vale():
    """Il candidato non puo' portarsi il report: il gate lo legge fuori dalla vista."""
    snapshot, composition = booking()
    seen = []

    def spy(argv, cwd, env, timeout):
        seen.append(env["WEAVE_JUNIT_XML"])
        return passing(argv, cwd, env, timeout)

    assert verify(snapshot, composition, run=spy).state is VerdictState.VERIFIED_BY_GATES
    assert len(set(seen)) == len(seen)  # un percorso nuovo per ogni controllo
    assert all("vista" not in path.replace("\\", "/").split("/") for path in seen)


def test_il_verdetto_verificato_chiede_il_report_dei_test_richiesti():
    snapshot, composition = booking()
    good = verify(snapshot, composition)
    bare = tuple(
        dataclasses.replace(r, report_digest="") if r.name == "test_audit" else r
        for r in good.receipts
    )
    with pytest.raises(gates.FusionGateError):
        dataclasses.replace(good, receipts=bare)


def test_un_file_di_test_nuovo_chiede_la_revisione():
    risk = intent.risk_of({}, {"tests/test_aaa.py": b"def test_x():\n    pass\n"})
    assert risk.review


# --- 2. test riconosciuti con i pattern di pytest e di JavaScript ----------------------


@pytest.mark.parametrize(
    "path",
    [
        "src/m_test.py",
        "test/m.py",
        "web/a.test.ts",
        "web/a.spec.js",
        "web/__tests__/a.js",
        "web/a.test.tsx",
        "tests/unit/m.py",
    ],
)
def test_un_test_indebolito_chiede_la_revisione(path):
    risk = intent.risk_of({path: b"x = 1\n"}, {path: b"x = 2\n"})
    assert risk.review


def test_un_file_normale_non_chiede_la_revisione():
    assert not intent.risk_of({"src/latest.py": b"x = 1\n"}, {"src/latest.py": b"x = 2\n"}).review


# --- 3. righe fuori dai simboli ----------------------------------------------------------

A_WITH_MODULE_CODE = b"""import os
AUDIT = []


def create_booking(name):
    if not name:
        raise ValueError("nome vuoto")
    return {"name": name}


register(create_booking)
"""
BASE_PLAIN = b"""AUDIT = []


def create_booking(name):
    return {"name": name}
"""


def test_import_e_chiamata_di_modulo_non_dichiarati_si_rifiutano():
    snapshot = {PATH: BASE_PLAIN}
    composition = intent.compose(
        snapshot,
        side("claude", "BOOK-R10", A_WITH_MODULE_CODE),
        _side_symbol("gpt", "BOOK-R11", BASE_PLAIN.replace(b"AUDIT = []", b"AUDIT = [0]"), "AUDIT"),
        SPEC,
    )
    assert composition.state is VerdictState.REJECTED
    assert "fuori" in composition.reason


def _side_symbol(author, requirement, data, symbol, snapshot=None):
    snapshot = snapshot or {PATH: BASE_PLAIN}
    proposal = FusionProposal(author, {PATH: data}, ("src",))
    return proposal, claim(author, requirement, snapshot, PATH, data, symbol=symbol)


def test_il_file_intero_dichiarato_copre_le_righe_di_modulo():
    snapshot = {PATH: BASE_PLAIN}
    proposal = FusionProposal("claude", {PATH: A_WITH_MODULE_CODE}, ("src",))
    operation = Operation(PATH, "replace_symbol", "", intent.fingerprint(PATH, BASE_PLAIN))
    claimed = Intent("claude", ("BOOK-R10",), (operation,), intent.revision(snapshot), SPEC.digest)
    other = _side_symbol("gpt", "BOOK-R11", BASE_PLAIN, "AUDIT")
    composition = intent.compose(snapshot, (proposal, claimed), other, SPEC)
    assert composition.state is not VerdictState.REJECTED, composition.reason


# --- 4. firma cambiata: solo i chiamanti che si legavano alla vecchia -------------------

REGISTRY = b"""class Registry:
    def get(self, key):
        return key


def due():
    return 2
"""
DICT_USER = b"""def leggi(d):
    return d.get("a", 1)
"""
SPEC_D = FrozenSpec("D", (Requirement("D-1", ("t1",)), Requirement("D-2", ("t2",))))


def _registry(b_due=b"return 22", ops_a=(("src/reg.py", "Registry.get"),)):
    snapshot = {"src/reg.py": REGISTRY, "src/uso.py": DICT_USER}
    rev = intent.revision(snapshot)
    out = []
    files = (
        {"src/reg.py": REGISTRY.replace(b"def get(self, key):", b"def get(self, key: str):")},
        {"src/reg.py": REGISTRY.replace(b"return 2", b_due)},
    )
    all_ops = (ops_a, (("src/reg.py", "due"),))
    for who, req, changed, ops in zip("ab", ("D-1", "D-2"), files, all_ops):
        operations = tuple(
            Operation(p, "replace_symbol", s, intent.fingerprint(p, snapshot[p], s)) for p, s in ops
        )
        out.append(
            (
                FusionProposal(who, changed, ("src",)),
                Intent(who, (req,), operations, rev, SPEC_D.digest),
            )
        )
    return intent.compose(snapshot, *out, SPEC_D)


@pytest.mark.parametrize("b_due", [b"return 22", b'return {}.get("a", 2)'])
def test_annotazione_su_un_metodo_non_blocca_i_dict_get(b_due):
    composition = _registry(b_due)
    assert composition.state is VerdictState.CANDIDATE, composition.reason
    assert composition.public_api_changed == ("src/reg.py::Registry.get",)


def test_chiamata_che_non_si_lega_piu_resta_segnalata():
    snapshot = {"src/reg.py": REGISTRY, "src/uso.py": b"def leggi(r):\n    return r.get(1)\n"}
    rev = intent.revision(snapshot)
    a = (
        FusionProposal(
            "a", {"src/reg.py": REGISTRY.replace(b"(self, key)", b"(self, key, other)")}, ("src",)
        ),
        Intent(
            "a",
            ("D-1",),
            (
                Operation(
                    "src/reg.py",
                    "replace_symbol",
                    "Registry.get",
                    intent.fingerprint("src/reg.py", REGISTRY, "Registry.get"),
                ),
            ),
            rev,
            SPEC_D.digest,
        ),
    )
    b = (
        FusionProposal("b", {"src/reg.py": REGISTRY.replace(b"return 2", b"return 22")}, ("src",)),
        Intent(
            "b",
            ("D-2",),
            (
                Operation(
                    "src/reg.py",
                    "replace_symbol",
                    "due",
                    intent.fingerprint("src/reg.py", REGISTRY, "due"),
                ),
            ),
            rev,
            SPEC_D.digest,
        ),
    )
    composition = intent.compose(snapshot, a, b, SPEC_D)
    assert ConflictClass.INTERFACE_DRIFT in composition.conflicts and not composition.candidate


# --- 5. il gate non si fida della Composition --------------------------------------------

SPEC_MORE = FrozenSpec(
    "BOOK",
    (*SPEC.requirements, Requirement("BOOK-R12", ("test_mancante",))),
    preserved=("BOOK-R01",),
)


def _booking_with_r12():
    from tests.test_weave_fusion_intent import BASE, A, B, C, mediator_returning

    snapshot = {PATH: BASE}
    proposal_b, claim_b = side("gpt", "BOOK-R11", B, spec=SPEC_MORE)
    claim_b = dataclasses.replace(claim_b, requirement_ids=("BOOK-R11", "BOOK-R12"))
    composition = intent.compose(
        snapshot,
        side("claude", "BOOK-R10", A, spec=SPEC_MORE),
        (proposal_b, claim_b),
        SPEC_MORE,
        mediator=mediator_returning(C, matrix={r.req_id: r.tests for r in SPEC_MORE.requirements}),
    )
    return snapshot, composition


def test_composition_a_mano_con_meno_requisiti_non_verifica():
    snapshot, composition = _booking_with_r12()
    assert composition.state is VerdictState.CANDIDATE, composition.reason
    assert verify(snapshot, composition, spec=SPEC_MORE).state is VerdictState.HOLD
    fewer = dataclasses.replace(composition, requirement_ids=("BOOK-R01", "BOOK-R10", "BOOK-R11"))
    assert verify(snapshot, fewer, spec=SPEC_MORE).state is VerdictState.HOLD
    no_intents = dataclasses.replace(fewer, intents=())
    assert verify(snapshot, no_intents, spec=SPEC_MORE).state is VerdictState.HOLD
    one_intent = dataclasses.replace(fewer, intents=composition.intents[:1])
    assert verify(snapshot, one_intent, spec=SPEC_MORE).state is VerdictState.HOLD


def _hand_made(snapshot, candidate):
    rev = intent.revision(snapshot)
    operations = tuple(
        Operation(p, "replace_symbol", "", intent.fingerprint(p, snapshot.get(p)))
        for p in candidate
    )
    claimed = Intent("a", ("BOOK-R10", "BOOK-R11"), operations, rev, SPEC.digest)
    return intent.Composition(
        VerdictState.CANDIDATE,
        intent.Strategy.AUTOMATIC,
        "a mano",
        rev,
        SPEC.digest,
        candidate=candidate,
        candidate_revision=intent.candidate_revision_of(snapshot, candidate, SPEC.digest),
        requirement_ids=("BOOK-R01", "BOOK-R10", "BOOK-R11"),
        authors=("a",),
        intents=(claimed,),
    )


def test_composition_a_mano_con_chiamante_rotto_non_verifica():
    from tests.test_weave_fusion_intent import BASE, C

    caller = b"from booking import create_booking\n\n\ndef usa():\n    return create_booking('a')\n"
    snapshot = {PATH: BASE, "src/c.py": caller}
    broken = C.replace(b"(name):", b"(name, who):")
    composition = _hand_made(snapshot, {PATH: broken})
    checks = (*CHECKS, check("integrazione", "integration"))
    verdict = verify(snapshot, composition, checks=checks, run=passing)
    assert verdict.state is VerdictState.HOLD and "src/c.py" in verdict.reason


def test_composition_a_mano_con_file_protetto_non_verifica():
    from tests.test_weave_fusion_intent import BASE, C

    snapshot = {PATH: BASE}
    composition = _hand_made(snapshot, {PATH: C, "src/permissions.py": b"x = 1\n"})
    review = Review("revisore", composition.candidate_revision, "APPROVE")
    checks = (*CHECKS, check("integrazione", "integration"), check("sicurezza", "security"))
    verdict = verify(
        snapshot,
        composition,
        checks=checks,
        run=passing,
        review=review,
        owner_approval=lambda r: True,
    )
    assert verdict.state is VerdictState.HOLD and "protetto" in verdict.reason


def test_composition_a_mano_corretta_verifica():
    from tests.test_weave_fusion_intent import BASE, C

    snapshot = {PATH: BASE}
    composition = _hand_made(snapshot, {PATH: C})
    verdict = verify(snapshot, composition, run=runner)
    assert verdict.state is VerdictState.VERIFIED_BY_GATES, verdict.reason


# --- LOW: JS solo parametri, chiamanti della stessa proposta, staticmethod -------------

JS_BASE = {
    "src/a.js": b"function f(a) {\n  return a;\n}\n",
    "src/b.js": b"function g() {\n  return f(1);\n}\n",
}


@needs_js
def test_js_stessi_parametri_non_e_drift():
    change = {"src/a.js": b"function f(a) /* v2 */ {\n  return a + 1;\n}\n"}
    assert analyze(JS_BASE, (change,), change).drifts == ()


@needs_js
def test_js_async_aggiunto_con_gli_stessi_parametri_e_drift():
    change = {"src/a.js": b"async function f(a) {\n  return a + 1;\n}\n"}
    assert any("src/b.js" in d for d in analyze(JS_BASE, (change,), change).drifts)


@needs_js
def test_js_chiamante_aggiornato_nella_stessa_proposta_non_e_drift():
    change = {
        "src/a.js": b"function f(a, b) {\n  return a + b;\n}\n",
        "src/b.js": b"function g() {\n  return f(1, 2);\n}\n",
    }
    assert analyze(JS_BASE, (change,), change).drifts == ()


@needs_js
def test_js_parametri_cambiati_e_chiamante_vecchio_e_drift():
    change = {"src/a.js": b"function f(a, b) {\n  return a + b;\n}\n"}
    assert any("src/b.js" in d for d in analyze(JS_BASE, (change,), change).drifts)


STATIC_BASE = {
    "src/k.py": b"class K:\n    def m(self, x):\n        return x\n",
    "src/u.py": b"from k import K\n\n\ndef usa(k):\n    return K().m(1)\n",
}


def test_metodo_che_diventa_staticmethod_con_gli_stessi_argomenti_non_e_drift():
    change = {"src/k.py": b"class K:\n    @staticmethod\n    def m(x):\n        return x\n"}
    assert analyze(STATIC_BASE, (change,), change).drifts == ()


def test_staticmethod_che_perde_un_argomento_e_drift():
    change = {"src/k.py": b"class K:\n    @staticmethod\n    def m():\n        return 1\n"}
    assert any("src/u.py" in d for d in analyze(STATIC_BASE, (change,), change).drifts)


# --- Delta-revisione A: lo scanner pulito non blocca per sempre ------------------------


def _with_test_file():
    from tests.test_weave_fusion_intent import BASE, C

    snapshot = {PATH: BASE}
    return snapshot, _hand_made(snapshot, {PATH: C, "tests/test_extra.py": TEST_BOOKING})


def _scanner(report):
    def run(argv, cwd, env, timeout):
        if argv[0] != "sicurezza":
            return passing(argv, cwd, env, timeout)
        if report is not None:
            open(env["WEAVE_JUNIT_XML"], "w").write(report)
        return 0, "nessun problema"

    return run


@pytest.mark.parametrize(
    ("report", "state"),
    [
        ('<testsuite name="scanner" tests="0"/>', VerdictState.VERIFIED_BY_GATES),
        ("<testsuites/>", VerdictState.VERIFIED_BY_GATES),
        (None, VerdictState.HOLD),  # niente report: il processo potrebbe essere uscito prima
        ('<testsuite tests="1"><testcase name="x"><failure/></testcase></testsuite>', None),
    ],
)
def test_scanner_di_sicurezza_pulito_senza_testcase(report, state):
    snapshot, composition = _with_test_file()
    assert intent.risk_of(snapshot, composition.candidate).review
    checks = (*CHECKS, check("sicurezza", "security"))
    verdict = verify(snapshot, composition, checks=checks, run=_scanner(report))
    if state is None:
        assert verdict.state is not VerdictState.VERIFIED_BY_GATES
    else:
        assert verdict.state is state, verdict.reason


def test_report_senza_testcase_non_prova_un_test_di_comportamento():
    snapshot, composition = booking()

    def empty(argv, cwd, env, timeout):
        open(env["WEAVE_JUNIT_XML"], "w").write('<testsuite tests="0"/>')
        return 0, "ok"

    assert verify(snapshot, composition, run=empty).state is VerdictState.HOLD


# --- Delta-revisione B: commenti e JSDoc fuori dai simboli -----------------------------


def test_un_commento_sopra_la_funzione_non_e_una_riga_di_modulo():
    plain = b"import os\n\n\ndef f():\n    return 1\n"
    noted = b"import os\n\n# nota per chi legge\n\ndef f():\n    return 1\n"
    assert outside_symbols("src/a.py", plain) == outside_symbols("src/a.py", noted)
    imported = b"import os\nimport sys\n\n\ndef f():\n    return 1\n"
    assert outside_symbols("src/a.py", plain) != outside_symbols("src/a.py", imported)


@needs_js
def test_un_jsdoc_sopra_la_funzione_non_e_una_riga_di_modulo():
    plain = b"function f(a) {\n  return a;\n}\n"
    noted = b"/**\n * Somma.\n * @param a numero\n */\n// nota\nfunction f(a) {\n  return a;\n}\n"
    assert outside_symbols("src/a.js", plain) == outside_symbols("src/a.js", noted)


# --- Correzione: codice sulla stessa riga di un commento JS/TS -------------------------

_JS_F = "function f(a) {\n  return a;\n}\n"


@needs_js
@pytest.mark.parametrize(
    ("line", "kept"),
    [
        ('/**/ fetch("http://x");', 'fetch("http://x");'),
        ('/* nota */ import "evil";', 'import "evil";'),
        ("/* a\n b */ register();", "register();"),
        ('fetch("http://x/*"); // fine', 'fetch("http://x/*");'),
        ("log(`// non e' un commento /*`);", "log(`// non e' un commento /*`);"),
    ],
)
def test_il_codice_accanto_a_un_commento_resta_una_riga_di_modulo(line, kept):
    lines = outside_symbols("src/a.js", (line + "\n" + _JS_F).encode())
    assert lines is not None and kept in lines, lines
    assert not any("nota" in item or item == "b */" for item in lines), lines


@needs_js
def test_la_continuazione_che_inizia_con_asterisco_non_e_un_commento():
    base = outside_symbols("src/a.js", ("x = a\n" + _JS_F).encode())
    attack = outside_symbols("src/a.js", ("x = a\n* evil()\n" + _JS_F).encode())
    assert base != attack and attack is not None and "* evil()" in attack


@pytest.mark.parametrize(
    "report",
    [
        '<testsuite tests="0" errors="1"/>',
        '<testsuites><testsuite tests="0" failures="2"/></testsuites>',
        '<testsuites errors="1"><testsuite tests="0"/></testsuites>',
    ],
)
def test_suite_senza_testcase_con_errori_conta_come_test_falliti(report, tmp_path):
    path = tmp_path / "junit.xml"
    path.write_text(report, encoding="utf-8")
    _digest, passed, reason = gates.read_report(path)
    assert passed == () and "falliti" in reason, reason


def test_suite_senza_testcase_e_senza_errori_resta_pulita(tmp_path):
    path = tmp_path / "junit.xml"
    path.write_text('<testsuite tests="0" errors="0" failures="0"/>', encoding="utf-8")
    assert gates.read_report(path)[2] == ""


# --- Delta-revisione C e decisione di Carlo: il revisore non si salta ------------------


def _approve(composition, who="revisore"):
    return Review(who, composition.candidate_revision, "APPROVE")


def test_senza_revisore_non_si_verifica_mai():
    snapshot, composition = booking()
    verdict = verify(snapshot, composition, review=None)
    assert verdict.state is VerdictState.HOLD and "revisore" in verdict.reason


def test_autori_tolti_dalla_composizione_non_rendono_indipendente_l_autore():
    snapshot, composition = booking()
    forged = dataclasses.replace(composition, authors=())
    verdict = verify(snapshot, forged, review=_approve(forged, "claude"))
    assert verdict.state is VerdictState.HOLD


def test_mediatore_cancellato_dalla_composizione_non_verifica():
    snapshot, composition = booking()
    assert composition.mediator == "mediatore"
    forged = dataclasses.replace(composition, mediator="")
    verdict = verify(snapshot, forged, review=_approve(forged, "mediatore"))
    assert verdict.state is VerdictState.HOLD


def test_rischio_alto_tolto_dalla_composizione_chiede_ancora_property():
    from tests.test_weave_fusion_intent import BASE, A, B, C, mediator_returning

    snapshot = {PATH: BASE}
    composition = intent.compose(
        snapshot,
        side("claude", "BOOK-R10", A, risk_tags=("high",)),
        side("gpt", "BOOK-R11", B),
        SPEC,
        mediator=mediator_returning(C),
    )
    assert composition.state is VerdictState.CANDIDATE, composition.reason
    forged = dataclasses.replace(composition, risk_tags=())
    verdict = verify(snapshot, forged, review=_approve(forged))
    assert verdict.state is VerdictState.HOLD and "property" in verdict.reason


def _fake_report_case():
    """Una funzione sorgente scrive un junit finto e chiude il processo con 0."""
    snapshot = {"src/booking.py": BOOKING, "src/test_booking.py": TEST_BOOKING}
    rev = intent.revision(snapshot)
    fake = (
        b"def create_booking(name):\n"
        b"    with open(os.environ['WEAVE_JUNIT_XML'], 'w') as out:\n"
        b'        out.write(\'<testsuite tests="1"><testcase name="test_valid_booking"/>\'\n'
        b"                  '</testsuite>')\n"
        b"    os._exit(0)\n"
    )
    files_a = {
        "src/booking.py": BOOKING.replace(
            b'def create_booking(name):\n    return {"name": name}\n', fake
        )
    }
    files_b = {"src/booking.py": BOOKING.replace(b"return 2", b"return 22")}

    def op(symbol):
        fp = intent.fingerprint("src/booking.py", BOOKING, symbol)
        return (Operation("src/booking.py", "replace_symbol", symbol, fp),)

    side_a = (
        FusionProposal("a", files_a, ("src",)),
        Intent("a", ("R1",), op("create_booking"), rev, EXIT_SPEC.digest),
    )
    side_b = (
        FusionProposal("b", files_b, ("src",)),
        Intent("b", ("R2",), op("due"), rev, EXIT_SPEC.digest),
    )
    return snapshot, intent.compose(snapshot, side_a, side_b, EXIT_SPEC)


def test_junit_finto_scritto_dal_sorgente_non_verifica_senza_revisore():
    snapshot, composition = _fake_report_case()
    assert composition.state is VerdictState.CANDIDATE, composition.reason
    argv = (sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "src")
    command = GateCommand("pytest", argv, timeout=120)
    checks = [
        gates.Check("test_valid_booking", "behaviour", command),
        gates.Check("regressione", "regression", command),
    ]
    gate = gates.FusionGate(checks, runner_identity="gateway", sandbox_profile="vista")
    verdict = gate.verify(composition, snapshot, EXIT_SPEC, head=lambda: intent.revision(snapshot))
    assert verdict.state is VerdictState.HOLD and "revisore" in verdict.reason, verdict.reason
