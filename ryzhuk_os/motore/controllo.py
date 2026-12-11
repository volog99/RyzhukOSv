"""Controlli statici sui plugin del motore (spec motore, 2.2, 2.6 e criteri 3 e 6).

- `problemi_sorgente` / `problemi_plugin`: scansione AST del modulo di un plugin; un plugin passa solo dal
  `Contesto` e dai contratti del motore. Per ogni modulo importabile c'e' un elenco di nomi ammessi
  (`NOMI_PER_MODULO`), che vale sia per `from x import nome` sia per `import x; x.nome`: cosi' un modulo
  ammesso non fa da ponte verso quelli che riespone (`typing.sys`, `dataclasses.inspect`). Niente accesso ad
  attributi per stringa (`getattr`, `operator.attrgetter`, `str.format`), niente `open`/`input`.
- E' una difesa in profondita', non una sandbox: il confine vero resta il `Contesto` a porte strette, e
  l'isolamento dei plugin esterni (processo separato) e' materia della tappa MZ12.
- `fuori_perimetro_aggiunta`: i file di un diff che un'«aggiunta plugin» non dovrebbe toccare.
"""

from __future__ import annotations

import ast
import fnmatch
import inspect
import re
from collections.abc import Callable, Iterable
from types import ModuleType

import ryzhuk_os.contracts.motore as _contratti
import ryzhuk_os.motore.protocollo as _protocollo
from ryzhuk_os.motore.protocollo import PORTE

PACCHETTO_PLUGIN = "ryzhuk_os.motore.plugin"

Segnala = Callable[[ast.AST, str], None]


def _nomi_pubblici(modulo: ModuleType) -> frozenset[str]:
    """Nomi definiti nel modulo (non quelli che importa) e le sue costanti in maiuscolo."""
    return frozenset(
        nome
        for nome, valore in vars(modulo).items()
        if not nome.startswith("_")
        and (getattr(valore, "__module__", None) == modulo.__name__ or nome.isupper())
    )


def _nomi(testo: str) -> frozenset[str]:
    return frozenset(testo.split())


# Per ogni modulo, i soli nomi che un plugin puo' usare: calcolo e testo. Shell, rete, file, ambiente e
# import dinamici (os, sys, builtins, asyncio, subprocess, socket, importlib, operator...) restano fuori e
# passano dalle porte del Contesto. Un modulo non in elenco, anche di terze parti, e' rifiutato.
NOMI_PER_MODULO: dict[str, frozenset[str]] = {
    "ryzhuk_os.contracts.motore": _nomi_pubblici(_contratti),
    "ryzhuk_os.motore.protocollo": _nomi_pubblici(_protocollo),
    "__future__": _nomi("annotations"),
    "abc": _nomi("ABC abstractmethod"),
    "bisect": _nomi("bisect bisect_left bisect_right insort insort_left insort_right"),
    "collections": _nomi("ChainMap Counter OrderedDict defaultdict deque namedtuple"),
    "collections.abc": _nomi(
        "Callable Collection Container Generator Hashable Iterable Iterator Mapping MutableMapping"
        " MutableSequence MutableSet Sequence Set Sized"
    ),
    "dataclasses": _nomi(
        "FrozenInstanceError InitVar asdict astuple dataclass field fields is_dataclass replace"
    ),
    "datetime": _nomi("MAXYEAR MINYEAR date datetime time timedelta timezone"),
    "decimal": _nomi(
        "Decimal InvalidOperation ROUND_DOWN ROUND_HALF_EVEN ROUND_HALF_UP ROUND_UP localcontext"
    ),
    "difflib": _nomi("SequenceMatcher context_diff get_close_matches ndiff unified_diff"),
    "enum": _nomi("Enum Flag IntEnum IntFlag auto unique"),
    "fnmatch": _nomi("filter fnmatch fnmatchcase"),
    "fractions": _nomi("Fraction"),
    "functools": _nomi(
        "cache cached_property cmp_to_key lru_cache partial reduce total_ordering wraps"
    ),
    "heapq": _nomi("heapify heappop heappush heappushpop heapreplace merge nlargest nsmallest"),
    "itertools": _nomi(
        "accumulate chain combinations combinations_with_replacement compress count cycle"
        " dropwhile filterfalse groupby islice pairwise permutations product repeat starmap"
        " takewhile tee zip_longest"
    ),
    "json": _nomi("JSONDecodeError dumps loads"),
    "math": _nomi(
        "atan2 ceil comb copysign cos degrees dist e exp fabs factorial floor fsum gcd hypot inf"
        " isclose isfinite isinf isnan isqrt lcm log log10 log2 nan perm pi pow prod radians sin"
        " sqrt tan tau trunc"
    ),
    "numbers": _nomi("Complex Integral Number Rational Real"),
    "re": _nomi(
        "A ASCII DOTALL I IGNORECASE M MULTILINE Match Pattern S VERBOSE X compile error escape"
        " findall finditer fullmatch match search split sub subn"
    ),
    "statistics": _nomi(
        "StatisticsError fmean mean median median_high median_low mode multimode pstdev"
        " pvariance quantiles stdev variance"
    ),
    "string": _nomi(
        "Template ascii_letters ascii_lowercase ascii_uppercase capwords digits punctuation"
        " whitespace"
    ),
    "textwrap": _nomi("dedent fill indent shorten wrap"),
    "typing": _nomi(
        "Any Callable ClassVar Dict Final FrozenSet Generic Iterable Iterator List Literal Mapping"
        " NamedTuple NoReturn Optional Protocol Sequence Set TYPE_CHECKING Tuple Type TypeVar"
        " TypedDict Union cast overload runtime_checkable"
    ),
    "uuid": _nomi("NAMESPACE_DNS NAMESPACE_URL UUID uuid4 uuid5"),
    "zoneinfo": _nomi("ZoneInfo"),
}
# Pacchetti che portano solo ai moduli in elenco (`import ryzhuk_os.contracts.motore` lega `ryzhuk_os`).
MODULI_NOTI = frozenset(NOMI_PER_MODULO) | frozenset(
    ".".join(modulo.split(".")[:fine])
    for modulo in NOMI_PER_MODULO
    for fine in range(1, modulo.count(".") + 1)
)
NOMI_VIETATI = frozenset(
    {
        "eval",
        "exec",
        "compile",
        "globals",
        "vars",
        "getattr",
        "setattr",
        "delattr",
        # Spec 2.2: il plugin legge e scrive solo attraverso il Contesto.
        "open",
        "input",
        "breakpoint",
    }
)
NOMI_DUNDER_AMMESSI = frozenset({"__name__"})
ATTRIBUTI_DUNDER_AMMESSI = frozenset({"__init__"})
ATTRIBUTI_VIETATI = frozenset(
    {
        "store",
        "set_flag",
        "set_setting",
        "setting",
        "delete_setting",
        "add_credential",
        "credential",
        "credentials",
    }
)
# `'{0._porte}'.format(ctx)` legge attributi da una stringa, fuori dalla vista della scansione.
ATTRIBUTI_PER_STRINGA = frozenset({"format", "format_map"})
NOME_VALIDO = re.compile(r"^[a-z0-9_]+$")


def _modulo_assoluto(nodo: ast.ImportFrom, pacchetto: str) -> str:
    if not nodo.level:
        return nodo.module or ""
    parti = pacchetto.split(".")
    base = parti[: max(len(parti) - nodo.level + 1, 0)]
    return ".".join(base + ([nodo.module] if nodo.module else []))


def _problema_modulo(modulo: str) -> str:
    if modulo in NOMI_PER_MODULO:
        return ""
    if modulo.split(".")[0] == "ryzhuk_os":
        return f"importa {modulo}: un plugin usa solo il Contesto e i contratti del motore"
    return f"importa {modulo}: modulo non in elenco; shell, rete e file passano dalle porte del Contesto"


def _nome_fuori_elenco(modulo: str, nome: str) -> str:
    return f"usa {modulo}.{nome}: nome non in elenco per {modulo}"


def _dunder(nome: str) -> bool:
    return len(nome) > 4 and nome.startswith("__") and nome.endswith("__")


def _nomi_contesto(albero: ast.AST) -> set[str]:
    """Parametri che portano il contesto: chiamati `ctx` o annotati `Contesto`."""
    nomi = {"ctx"}
    for nodo in ast.walk(albero):
        if isinstance(nodo, ast.arg) and nodo.annotation is not None:
            testo = ast.unparse(nodo.annotation)
            if testo.split(".")[-1].strip("'\"") == "Contesto":
                nomi.add(nodo.arg)
    return nomi


def _import(albero: ast.AST, pacchetto: str, segnala: Segnala) -> dict[str, str]:
    """Giudica gli import; restituisce i nomi locali che portano un modulo, con il modulo."""
    moduli: dict[str, str] = {}
    for nodo in ast.walk(albero):
        if isinstance(nodo, ast.Import):
            for alias in nodo.names:
                testo = _problema_modulo(alias.name)
                if testo:
                    segnala(nodo, testo)
                elif alias.asname:
                    moduli[alias.asname] = alias.name
                else:
                    radice = alias.name.split(".")[0]
                    moduli[radice] = radice
        elif isinstance(nodo, ast.ImportFrom):
            modulo = _modulo_assoluto(nodo, pacchetto)
            for alias in nodo.names:
                if alias.name == "*":
                    segnala(nodo, f"importa tutto da {modulo}: si importano i nomi uno a uno")
                elif f"{modulo}.{alias.name}" in NOMI_PER_MODULO:
                    moduli[alias.asname or alias.name] = f"{modulo}.{alias.name}"
                elif modulo in NOMI_PER_MODULO:
                    if alias.name not in NOMI_PER_MODULO[modulo]:
                        segnala(nodo, _nome_fuori_elenco(modulo, alias.name))
                elif modulo in MODULI_NOTI:
                    segnala(nodo, _problema_modulo(f"{modulo}.{alias.name}"))
                else:
                    segnala(nodo, _problema_modulo(modulo))
    return moduli


def _uso_moduli(albero: ast.AST, moduli: dict[str, str], segnala: Segnala) -> None:
    """Un nome che porta un modulo si usa solo come `modulo.nome`, con il nome nell'elenco del modulo."""
    padri = {figlio: nodo for nodo in ast.walk(albero) for figlio in ast.iter_child_nodes(nodo)}
    for nodo in ast.walk(albero):
        if not (isinstance(nodo, ast.Name) and nodo.id in moduli):
            continue
        corrente: ast.AST = nodo
        percorso = moduli[nodo.id]
        while True:
            padre = padri.get(corrente)
            if not (isinstance(padre, ast.Attribute) and padre.value is corrente):
                segnala(nodo, f"usa il modulo {percorso} come valore: si usano solo i suoi nomi")
                break
            figlio = f"{percorso}.{padre.attr}"
            if figlio in MODULI_NOTI:
                percorso, corrente = figlio, padre
                continue
            if padre.attr not in NOMI_PER_MODULO.get(percorso, frozenset()):
                segnala(nodo, _nome_fuori_elenco(percorso, padre.attr))
            break


def _attributo(nodo: ast.Attribute, contesto: set[str], segnala: Segnala) -> None:
    privato_altrui = nodo.attr.startswith("_") and not (
        isinstance(nodo.value, ast.Name) and nodo.value.id in ("self", "cls")
    )
    if _dunder(nodo.attr) and nodo.attr not in ATTRIBUTI_DUNDER_AMMESSI:
        segnala(nodo, f"usa .{nodo.attr}: gli attributi speciali non sono per i plugin")
    elif privato_altrui and not _dunder(nodo.attr):
        segnala(nodo, f"usa .{nodo.attr}: un plugin non tocca le parti private di altri oggetti")
    elif nodo.attr in ATTRIBUTI_VIETATI:
        segnala(nodo, f"usa .{nodo.attr}: store, flag e credenziali non sono per i plugin")
    elif nodo.attr in ATTRIBUTI_PER_STRINGA:
        segnala(
            nodo, f"usa .{nodo.attr}: niente attributi letti da una stringa, si usano le f-string"
        )
    elif isinstance(nodo.value, ast.Name) and nodo.value.id in contesto and nodo.attr not in PORTE:
        segnala(nodo, f"usa ctx.{nodo.attr}: il contesto ha solo le porte {', '.join(PORTE)}")


def problemi_sorgente(sorgente: str, pacchetto: str = PACCHETTO_PLUGIN) -> list[str]:
    """Problemi del sorgente di un plugin, in italiano; lista vuota se il plugin rispetta il contratto."""
    if not (sorgente or "").strip():
        return []
    try:
        albero = ast.parse(sorgente)
    except (SyntaxError, ValueError) as errore:
        riga = getattr(errore, "lineno", None) or 0
        return [f"sorgente non leggibile (errore di sintassi alla riga {riga})"]

    problemi: list[str] = []

    def segnala(nodo: ast.AST, testo: str) -> None:
        problemi.append(f"riga {getattr(nodo, 'lineno', 0)}: {testo}")

    moduli = _import(albero, pacchetto, segnala)
    _uso_moduli(albero, moduli, segnala)
    contesto = _nomi_contesto(albero)
    for nodo in ast.walk(albero):
        if isinstance(nodo, ast.Name) and (
            nodo.id in NOMI_VIETATI or (_dunder(nodo.id) and nodo.id not in NOMI_DUNDER_AMMESSI)
        ):
            segnala(nodo, f"usa {nodo.id}: vietato in un plugin")
        elif isinstance(nodo, ast.Attribute):
            _attributo(nodo, contesto, segnala)
    return problemi


def problemi_plugin(plugin: object) -> list[str]:
    """Scansione del modulo intero in cui e' definita la classe del plugin."""
    try:
        modulo = inspect.getmodule(type(plugin))
        if modulo is None:
            raise TypeError("modulo del plugin non trovato")
        sorgente = inspect.getsource(modulo)
    except (OSError, TypeError):
        return ["sorgente del plugin non leggibile: senza sorgente non si puo' controllare"]
    return problemi_sorgente(sorgente, getattr(modulo, "__package__", None) or PACCHETTO_PLUGIN)


def _normalizza(percorso: str) -> str:
    return (percorso or "").strip().replace("\\", "/")


def fuori_perimetro_aggiunta(
    percorsi: Iterable[str], nome: str, cambia_contratto: bool = False
) -> list[str]:
    """I file di un diff fuori dal perimetro di «aggiunta plugin» (spec 2.6), nell'ordine dato."""
    if not isinstance(nome, str) or not NOME_VALIDO.match(nome):
        raise ValueError(
            "nome del plugin non valido: solo lettere minuscole, cifre e trattino basso"
        )
    ammessi = {
        f"ryzhuk_os/motore/plugin/{nome}.py",
        "ryzhuk_os/motore/registro.py",
        "ryzhuk_os/feature_flags.py",
        "schemas/motore/soglie.default.json",
        f"tests/motore/test_{nome}.py",
    }
    if cambia_contratto:
        ammessi |= {"ryzhuk_os/contracts/motore.py", ".cline/memory/contract-registry.md"}
    fuori = []
    for grezzo in percorsi:
        percorso = _normalizza(grezzo)
        if not percorso or percorso in ammessi:
            continue
        if cambia_contratto and fnmatch.fnmatchcase(
            percorso, "schemas/contracts/motore-*.schema.json"
        ):
            continue
        fuori.append(percorso)
    return fuori
