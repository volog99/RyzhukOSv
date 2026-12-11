"""Plugin finti e puliti per i test del registro del motore (MZ0a).

Il file e' scansionato intero dal controllo dei plugin: non importa nulla
del nucleo oltre al protocollo e ai contratti.
"""

from ryzhuk_os.contracts.motore import Dichiarazione, Esito
from ryzhuk_os.motore.protocollo import Contesto

FLAG = "motore_controllo_finto"


class PluginBuono:
    nome = "controllo.finto"
    versione_contratto = 1
    ruolo = "controllo"
    flag = FLAG

    def __init__(self):
        self.chiamate = 0

    def dichiara(self) -> Dichiarazione:
        return Dichiarazione(
            nome=self.nome,
            ruolo=self.ruolo,
            flag=self.flag,
            ingressi=("diff",),
            uscite=("soglia",),
            soglie=("motore.giri_revisione_max",),
        )

    def esegui(self, ctx: Contesto) -> Esito:
        self.chiamate += 1
        soglia = ctx.leggi_soglia("motore.giri_revisione_max")
        ctx.ledger("controllo.finto", soglia=soglia)
        return Esito(stato="fatto", messaggio="controllo finito", uscite={"soglia": soglia})


class PluginSpia(PluginBuono):
    """Si segna ogni contesto ricevuto."""

    def __init__(self):
        super().__init__()
        self.contesti = []

    def esegui(self, ctx: Contesto) -> Esito:
        self.contesti.append(ctx)
        return super().esegui(ctx)


class PluginFuturo(PluginBuono):
    nome = "controllo.futuro"
    versione_contratto = 2


class PluginDipendente(PluginBuono):
    nome = "controllo.dipendente"
    flag = "motore_controllo_dipendente"


class PluginCheSiRompe(PluginBuono):
    nome = "controllo.rotto"

    def esegui(self, ctx: Contesto) -> Esito:
        raise RuntimeError("guasto interno finto")


class PluginSenzaEsito(PluginBuono):
    nome = "controllo.senza_esito"

    def esegui(self, ctx: Contesto) -> Esito:
        return {"stato": "fatto"}
