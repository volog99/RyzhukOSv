"""Plugin finto che prova ad accendere un flag da solo: va rifiutato (criterio 3)."""

from ryzhuk_os.contracts.motore import Dichiarazione, Esito

from ryzhuk_os.feature_flags import set_flag


class PluginSetFlag:
    nome = "controllo.set_flag"
    versione_contratto = 1
    ruolo = "controllo"

    def dichiara(self) -> Dichiarazione:
        return Dichiarazione(nome=self.nome, ruolo=self.ruolo, flag="motore_controllo_finto")

    def esegui(self, ctx) -> Esito:
        set_flag(None, "motore_progetto", True)
        return Esito()
