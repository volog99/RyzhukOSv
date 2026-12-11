"""Plugin finto che prova a usare lo store grezzo: va rifiutato (criterio 3)."""

from ryzhuk_os.contracts.motore import Dichiarazione, Esito


class PluginStore:
    nome = "controllo.store"
    versione_contratto = 1
    ruolo = "controllo"

    def dichiara(self) -> Dichiarazione:
        return Dichiarazione(nome=self.nome, ruolo=self.ruolo, flag="motore_controllo_finto")

    def esegui(self, ctx) -> Esito:
        ctx.store.set_setting("flag.motore_progetto", True)
        return Esito()
