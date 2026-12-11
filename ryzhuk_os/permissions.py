"""Cosa puo' fare chi, e chi lo decide: un posto solo.

Ogni potere di Ryzhuk OS passa di qui. Non perche' fosse impossibile sparpagliare
gli interruttori fra i moduli — e' anzi quello che succede da solo — ma perche'
un permesso che vive accanto al codice che lo usa e' un permesso che nessuno
trova, e quello che nessuno trova non viene mai spento.

Tre stati, non due:

    off     non si fa, e all'agente viene detto perche'
    ask     si fa solo se una persona risponde di si', adesso
    on      si fa, e resta scritto nel registro

La scala vale ovunque: il terzo stato e' quello che permette di dare un potere
senza doverlo dare per sempre. La regola per scegliere il valore predefinito e'
quella che usa Anthropic per la modalita' automatica di Claude Code: cio' che
e' solo lettura passa, cio' che e' reversibile dentro un perimetro noto passa,
tutto il resto si fa guardare in faccia.

Un permesso ha due piani. Il globale vale per tutti; quello dell'agente lo
stringe o lo allarga, e vince. Un potere non implementato lo dichiara, cosi'
il pannello lo mostra spento con il motivo invece di fingere che funzioni.
"""

from __future__ import annotations

from dataclasses import dataclass

__authoritative_service__ = "policy"

OFF, ASK, ON = "off", "ask", "on"
STATES = (OFF, ASK, ON)


class Capability:
    """Un potere: come si chiama, cosa comporta, quanto puo' fare male."""

    def __init__(
        self,
        key: str,
        group: str,
        label: str,
        help: str,
        default: str = OFF,
        danger: int = 1,
        ready: bool = True,
        why: str = "",
    ) -> None:
        self.key = key
        self.group = group
        self.label = label
        self.help = help
        self.default = default
        self.danger = danger  # 0 innocuo · 1 attenzione · 2 serio
        self.ready = ready  # implementato davvero?
        self.why = why  # se non lo e', perche'

    def as_dict(self) -> dict:
        return {
            "key": self.key,
            "group": self.group,
            "label": self.label,
            "help": self.help,
            "default": self.default,
            "danger": self.danger,
            "ready": self.ready,
            "why": self.why,
        }


CAPABILITIES: list[Capability] = [
    # -- quello che l'agente fa da solo, senza toccare niente fuori
    Capability(
        "rispondere",
        "Base",
        "Rispondere",
        "Chiamare il proprio modello e scrivere. Spento, l'agente esiste ma tace.",
        default=ON,
        danger=0,
    ),
    Capability(
        "memoria",
        "Base",
        "Ricordare",
        "Tenere appunti e archivio fra una conversazione e l'altra.",
        default=ON,
        danger=0,
    ),
    Capability(
        "memoria_scrittura",
        "Base",
        "Scriversi la memoria da solo",
        "Aggiungere o togliere i propri appunti durante il lavoro, invece di riceverli solo da te.",
        default=ON,
        danger=0,
    ),
    Capability(
        "conoscenza",
        "Base",
        "Consultare la conoscenza",
        "Aggiungere al contesto i pezzi dei documenti caricati che"
        " c'entrano con il lavoro in corso.",
        default=ON,
        danger=0,
    ),
    Capability(
        "indice_codice",
        "Base",
        "Consultare il codice del progetto",
        "Aggiungere al contesto i simboli del progetto (funzioni, classi,"
        " import) che c'entrano con il lavoro in corso.",
        default=ON,
        danger=0,
    ),
    Capability(
        "skills",
        "Base",
        "Usare le skill",
        "Vedere le procedure riusabili e ricevere le istruzioni di quelle"
        " che c'entrano con il lavoro in corso.",
        default=ON,
        danger=0,
    ),
    Capability(
        "compattazione",
        "Base",
        "Riassumere il passato",
        "Quando la conversazione si allunga, riassumere la parte vecchia"
        " invece di perderla. Costa una chiamata in piu'.",
        default=ON,
        danger=0,
    ),
    Capability(
        "cache",
        "Base",
        "Usare la cache del prompt",
        "Far pagare un decimo la parte di prompt gia' vista. Nessun"
        " effetto sul risultato, solo sul conto.",
        default=ON,
        danger=0,
    ),
    # -- lavorare in gruppo
    Capability(
        "stanze",
        "Gruppo",
        "Parlare nelle stanze",
        "Partecipare alle conversazioni di gruppo.",
        default=ON,
        danger=0,
    ),
    Capability(
        "missioni",
        "Gruppo",
        "Dirigere una missione",
        "Ricevere un obiettivo e organizzare gli altri agenti per raggiungerlo.",
        default=OFF,
        danger=1,
    ),
    Capability(
        "compiti",
        "Gruppo",
        "Usare la coda di compiti",
        "Aprire compiti, prenderli in carico e chiuderli nella coda che vedi sempre in alto.",
        default=ON,
        danger=0,
    ),
    Capability(
        "creare_agenti",
        "Gruppo",
        "Creare altri agenti",
        "Durante una missione, mettere in piedi nuovi agenti con ruolo, modello e capacita'.",
        default=ASK,
        danger=1,
    ),
    Capability(
        "instradare",
        "Gruppo",
        "Usare il router",
        "Far scegliere a un modello router a quale altro modello"
        " affidare una richiesta, prima di inoltrarla.",
        default=OFF,
        danger=1,
    ),
    # -- toccare il mondo
    Capability(
        "connettori",
        "Strumenti",
        "Usare i connettori",
        "Chiamare gli strumenti dei server MCP che gli hai assegnato.",
        default=ASK,
        danger=1,
    ),
    Capability(
        "comandi",
        "Strumenti",
        "Eseguire comandi",
        "Far girare comandi nella sua cartella di lavoro, fra quelli consentiti.",
        default=OFF,
        danger=2,
    ),
    Capability(
        "terminale",
        "Strumenti",
        "Usare il terminale",
        "Un terminale con stato che sopravvive fra un comando e l'altro:"
        " REPL, processi che restano su, `pdb`. E' il potere piu' ampio,"
        " perche' una sessione interattiva non si esaurisce in un comando.",
        default=OFF,
        danger=2,
    ),
    Capability(
        "fuori_recinto",
        "Strumenti",
        "Comandi fuori dal recinto",
        "Con Docker spento i comandi scelti da un modello (terminale degli agenti,"
        " agenti CLI creati da una missione) girano sul tuo computer, con i tuoi"
        " permessi, e possono leggere anche data/ della plancia. Ogni comando"
        " chiede il tuo si'; acceso, passano tutti senza chiedere.",
        default=ASK,
        danger=2,
    ),
    Capability(
        "agenti_esterni",
        "Strumenti",
        "Avviare un agente esterno",
        "Far partire una CLI di un altro fornitore (Claude Code, Codex, Gemini CLI,"
        " Copilot CLI) su una copia del progetto, con il tetto di spesa e il freno"
        " della plancia. Ogni avvio resta nel registro firmato.",
        default=ON,
        danger=2,
    ),
    Capability(
        "agenti_esterni_strumenti",
        "Strumenti",
        "Strumenti di un agente esterno",
        "Quando un agente esterno chiede di usare uno strumento (un comando, una"
        " scrittura), la domanda arriva qui. Si puo' regolare strumento per"
        " strumento; il silenzio e ogni errore valgono come un no.",
        default=ASK,
        danger=2,
    ),
    Capability(
        "codice",
        "Strumenti",
        "Modificare Ryzhuk OS",
        "Leggere il proprio codice sorgente, proporre modifiche,"
        " lanciare i test. L'applicazione della modifica e' un passo a"
        " parte.",
        default=OFF,
        danger=2,
    ),
    Capability(
        "weave",
        "Strumenti",
        "Usare Weave",
        "Chiedere a Weave, il programma esterno installato sul PC, i conflitti"
        " e il riassunto di un file nella sua cartella di lavoro. Solo lettura:"
        " il ponte non unisce e non scrive niente.",
        default=OFF,
        danger=1,
    ),
    Capability(
        "ccusage",
        "Strumenti",
        "Usare ccusage",
        "Chiedere a ccusage, il programma esterno installato sul PC, token e costi"
        " che Claude Code, Codex, Gemini CLI e Copilot CLI hanno scritto nei loro"
        " registri. Solo lettura, senza rete.",
        default=OFF,
        danger=1,
    ),
    Capability(
        "weave_scrittura",
        "Strumenti",
        "Lavorare sul progetto condiviso (Weave)",
        "Aprire una sessione sul progetto condiviso, prenotare file, proporre"
        " modifiche, farle verificare e promuoverle. Nessuna scrittura diretta:"
        " ogni modifica passa dal gateway e da un'approvazione.",
        default=OFF,
        danger=2,
    ),
    # -- il computer
    Capability(
        "schermo",
        "Computer",
        "Vedere lo schermo",
        "Catturare schermate del desktop. Solo lettura: guarda, non tocca.",
        default=OFF,
        danger=2,
    ),
    Capability(
        "mouse",
        "Computer",
        "Muovere il mouse",
        "Spostare il puntatore, cliccare, trascinare.",
        default=OFF,
        danger=2,
    ),
    Capability(
        "tastiera",
        "Computer",
        "Usare la tastiera",
        "Digitare testo e premere combinazioni di tasti.",
        default=OFF,
        danger=2,
    ),
    Capability(
        "compute",
        "Computer",
        "Provisionare macchine e cloud",
        "Creare VM, sandbox o risorse cloud entro budget e scadenza. Comporta"
        " spesa e privilegi: richiede sempre policy o conferma del proprietario.",
        default=OFF,
        danger=2,
        ready=False,
        why="Compute Broker in implementazione (Pacchetto 6)",
    ),
    Capability(
        "performance",
        "Computer",
        "Ottimizzare le prestazioni",
        "Applicare profili prestazionali basati su baseline e rollback. Le"
        " modifiche BIOS/overclock restano fuori dall'automazione ordinaria.",
        default=OFF,
        danger=2,
        ready=False,
        why="Performance Governor in implementazione (Pacchetto 6)",
    ),
    # Ambienti di lavoro e sessioni degli agenti (spec ambienti e sessioni, sezione 5). Tutte
    # spente di base; chi puo' cosa (capo, regia, gestore) lo decide `authorize`, sotto.
    Capability(
        "ambienti_lettura",
        "Ambienti e sessioni",
        "Vedere gli ambienti",
        "Elenco e dettaglio degli ambienti di lavoro: cartella, worktree, stato git, spazio."
        " Solo lettura.",
        default=OFF,
        danger=0,
    ),
    Capability(
        "ambienti_gestione",
        "Ambienti e sessioni",
        "Creare e modificare ambienti",
        "Creare un ambiente da un progetto, collegare un worktree o una cartella, cambiare"
        " strumenti, rete e mount, archiviare. Ogni modifica resta nel registro con l'impronta.",
        default=OFF,
        danger=1,
    ),
    Capability(
        "ambienti_segreti",
        "Ambienti e sessioni",
        "Collegare segreti a un ambiente",
        "Collegare per nome i segreti del broker a un ambiente: i valori non escono mai dal"
        " broker. Per la regia e il gestore si chiede sempre.",
        default=OFF,
        danger=2,
    ),
    Capability(
        "ambienti_elimina",
        "Ambienti e sessioni",
        "Eliminare un ambiente",
        "Rimuovere worktree e contenitore di un ambiente archiviato. La regia solo su ambienti"
        " puliti; il gestore mai.",
        default=OFF,
        danger=2,
    ),
    Capability(
        "sessioni_lettura",
        "Ambienti e sessioni",
        "Vedere le sessioni",
        "Elenco, stato e costi delle sessioni degli agenti; vista del terminale. Solo lettura.",
        default=OFF,
        danger=0,
    ),
    Capability(
        "sessioni_avvio",
        "Ambienti e sessioni",
        "Avviare una sessione",
        "Avviare un agente (interno o CLI esterna) dentro un ambiente, con un tetto di spesa"
        " in euro. Una sessione consuma token.",
        default=OFF,
        danger=2,
    ),
    Capability(
        "sessioni_input",
        "Ambienti e sessioni",
        "Scrivere in una sessione",
        "Mandare messaggi o tasti al terminale di una sessione o a un terminale della regia."
        " L'input resta nel registro, redatto. Il gestore non scrive mai.",
        default=OFF,
        danger=2,
    ),
    Capability(
        "sessioni_controllo",
        "Ambienti e sessioni",
        "Mettere in pausa, riprendere, fermare",
        "Pausa, ripresa, stop e chiusura di una sessione. Il gestore la usa per le regole"
        " automatiche.",
        default=OFF,
        danger=1,
    ),
    Capability(
        "sessioni_congela",
        "Ambienti e sessioni",
        "Congelare una sessione",
        "Sospendere i processi di una sessione e scongelarli. Il lavoro non si perde.",
        default=OFF,
        danger=1,
    ),
    Capability(
        "gestore_lettura",
        "Ambienti e sessioni",
        "Vedere il gestore delle sessioni",
        "Stato, soglie e decisioni del gestore delle sessioni. Solo lettura.",
        default=OFF,
        danger=0,
    ),
    Capability(
        "gestore_controllo",
        "Ambienti e sessioni",
        "Comandare il gestore delle sessioni",
        "Cambiare le soglie del gestore, forzare o annullare una sua decisione. Solo il capo.",
        default=OFF,
        danger=2,
    ),
]

BY_KEY = {capability.key: capability for capability in CAPABILITIES}

# Le manopole che non sono interruttori: numeri e limiti, tutti in un posto.
SETTINGS: list[dict] = [
    {
        "key": "pausa",
        "group": "Freno",
        "label": "Tutto fermo",
        "help": "Nessun agente parte finche' e' acceso. Il freno d'emergenza.",
        "type": "switch",
        "default": False,
        "danger": 0,
    },
    {
        "key": "tetto_giorno",
        "group": "Spesa",
        "label": "Tetto di spesa al giorno ($)",
        "help": "Raggiunto il tetto, nessun agente parte piu' fino a domani."
        " Zero vuol dire nessun limite.",
        "type": "number",
        "default": 0.0,
        "danger": 0,
    },
    {
        "key": "tetto_missione",
        "group": "Spesa",
        "label": "Tetto di spesa per missione ($)",
        "help": "Una missione che lo supera si ferma e lo dichiara.",
        "type": "number",
        "default": 0.0,
        "danger": 0,
    },
    {
        "key": "modalita_costi",
        "group": "Spesa",
        "label": "Modalita' costi",
        "help": "«zero_budget»: solo modelli locali o gratuiti, nessuna spesa,"
        " a pagamento rifiutato con errore esplicito. «budget_protetto»"
        " (predefinita): i modelli locali vincono a parita' di capacita', il"
        " resto entro i tetti sopra. «premium»: nessuna preferenza per il"
        " locale, come prima di questa impostazione.",
        "type": "select",
        "options": ["zero_budget", "budget_protetto", "premium"],
        "default": "budget_protetto",
        "danger": 0,
    },
    {
        "key": "router_modello",
        "group": "Spesa",
        "label": "Router locale (T-012)",
        "help": "Nome del modello Ollama che classifica le richieste instradate"
        " (es. «qwen3.5:9b»), cosi' la classificazione costa zero. Vuoto:"
        " la classificazione resta sul router configurato, come prima di"
        " questa impostazione. Se il router locale non risponde, si ricade"
        " sul modello deterministico.",
        "type": "text",
        "default": "",
        "danger": 0,
    },
    {
        "key": "mappa_ruoli_missione",
        "group": "Spesa",
        "label": "Ruoli di missione -> ruolo della squadra locale (T-019d)",
        "help": "Quando una missione dell'Assistant chiede un ruolo (es."
        " «executor») e nessun agente ha quel ruolo, questa mappa lo traduce"
        " nel ruolo della squadra locale (`local_team.choose_for_role`)."
        " Dizionario {ruolo missione: ruolo squadra}, per esempio"
        ' {"executor": "code", "reviewer": "general", "planner": "general"}.'
        " Vuoto o non valido: torna al default sopra.",
        "type": "json",
        "default": {"executor": "code", "reviewer": "general", "planner": "general"},
        "danger": 0,
    },
    {
        "key": "soglia_conferma_costo",
        "group": "Spesa",
        "label": "Soglia di conferma per chiamata ($)",
        "help": "In «budget_protetto», una stima oltre questa cifra passa dal"
        " Governor come «ask» (voce nella Owner Inbox) anche se il tetto del"
        " giorno non e' ancora raggiunto. Zero: nessuna soglia oltre al tetto.",
        "type": "number",
        "default": 0.0,
        "danger": 0,
    },
    {
        "key": "governor.monthly_cap_eur",
        "group": "Spesa",
        "label": "Tetto di spesa del mese (€)",
        "help": "Somma di tutte le chiamate a pagamento del mese, riserve aperte"
        " comprese: oltre il tetto la chiamata e' negata prima di partire."
        " Zero: nessuna chiamata a pagamento.",
        "type": "number",
        "default": 10.0,
        "danger": 0,
    },
    {
        "key": "governor.usd_per_eur",
        "group": "Spesa",
        "label": "Cambio: dollari per un euro",
        "help": "Si aggiorna a mano. Se non e' mai stato scritto vale 1,0, che"
        " conta la spesa per eccesso; dopo 30 giorni senza aggiornamento la"
        " riserva porta un avviso.",
        "type": "number",
        "default": 1.0,
        "danger": 0,
    },
    {
        "key": "attesa_approvazione",
        "group": "Approvazioni",
        "label": "Secondi di attesa per una risposta",
        "help": "Quanto aspetta un agente fermo a chiedere il permesso prima di"
        " rinunciare. Scaduto il tempo, l'azione viene rifiutata.",
        "type": "number",
        "default": 120,
        "danger": 0,
    },
    {
        "key": "avvisi_webhook",
        "group": "Avvisi",
        "label": "Indirizzo per gli avvisi (facoltativo)",
        "help": "Un indirizzo che riceve una POST quando una missione finisce, un"
        " agente chiede un permesso o la spesa si avvicina al tetto."
        " Vuoto: gli avvisi restano solo nella pagina.",
        "type": "text",
        "default": "",
        "danger": 0,
    },
    {
        "key": "avvisi_ntfy",
        "group": "Avvisi",
        "label": "Argomento ntfy.sh (facoltativo)",
        "help": "Un argomento ntfy.sh (es. «il-mio-hub») a cui mandare gli avvisi"
        " sul telefono. Vuoto: gli avvisi restano solo nella pagina e"
        " nell'indirizzo webhook.",
        "type": "text",
        "default": "",
        "danger": 0,
    },
    {
        "key": "soglia_latenza",
        "group": "Avvisi",
        "label": "Avvisa se una risposta supera (ms)",
        "help": "Quando una singola chiamata al modello dura piu' di questo, arriva"
        " un avviso (una volta ogni pochi minuti). Zero: nessun avviso.",
        "type": "number",
        "default": 0,
        "danger": 0,
    },
    {
        "key": "soglia_errori",
        "group": "Avvisi",
        "label": "Avvisa se il tasso di errori supera (%)",
        "help": "Quando la quota di chiamate al modello finite in errore supera"
        " questa percentuale, arriva un avviso (una volta ogni pochi"
        " minuti). Zero: nessun avviso.",
        "type": "number",
        "default": 0,
        "danger": 0,
    },
    {
        "key": "schermata_avvio",
        "group": "Aspetto",
        "label": "Schermata di avvio animata",
        "help": "All'apertura del programma il logo RyzhukOS si costruisce (circa"
        " 10 secondi; un clic o un tasto la saltano). Compare una volta per"
        " apertura: non si ripete ricaricando la pagina, ne' aprendo altre"
        " schede mentre il programma e' gia' aperto.",
        "type": "switch",
        "default": True,
        "danger": 0,
    },
    {
        "key": "cartella_progetto",
        "group": "Progetto",
        "label": "Cartella del progetto",
        "help": "La cartella che vedi e modifichi nel riquadro «file». Vuota vuol"
        " dire: la cartella di Ryzhuk OS stesso.",
        "type": "text",
        "default": "",
        "danger": 0,
    },
    {
        "key": "max_giri_stanza",
        "group": "Limiti",
        "label": "Giri massimi in una stanza",
        "help": "Tetto duro: una conversazione di gruppo finisce sempre.",
        "type": "number",
        "default": 12,
        "danger": 0,
    },
    {
        "key": "max_mosse_missione",
        "group": "Limiti",
        "label": "Mosse massime di una missione",
        "help": "Quante volte il capo puo' decidere prima di fermarsi. Zero vuol dire nessun limite.",
        "type": "number",
        "default": 0,
        "danger": 0,
    },
    {
        "key": "max_riprese",
        "group": "Limiti",
        "label": "Riprese massime per turno",
        "help": "Quante volte un agente puo' eseguire qualcosa, leggerne l'esito e"
        " riprovare dentro una sola risposta.",
        "type": "number",
        "default": 3,
        "danger": 0,
    },
    {
        "key": "contesto",
        "group": "Limiti",
        "label": "Budget di contesto (token)",
        "help": "Quanto passato viene passato a un agente a ogni turno, prima che venga tagliato.",
        "type": "number",
        "default": 24000,
        "danger": 0,
    },
    {
        "key": "telegram_token",
        "group": "Canali",
        "label": "Token del bot Telegram (facoltativo)",
        "help": "Il token del bot, da @BotFather. Vuoto: il bot resta spento.",
        "type": "text",
        "default": "",
        "danger": 0,
    },
    {
        "key": "telegram_agent",
        "group": "Canali",
        "label": "Agente a cui parla il bot Telegram",
        "help": "L'id o il nome dell'agente che risponde a chi scrive al bot.",
        "type": "text",
        "default": "",
        "danger": 0,
    },
    {
        "key": "mcp_server",
        "group": "Canali",
        "label": "Server MCP (espone agenti e stanze)",
        "help": "Acceso: altri programmi (Claude Desktop, Cursor) possono chiamare"
        " gli agenti come strumenti via POST /api/mcp/rpc.",
        "type": "switch",
        "default": True,
        "danger": 1,
    },
    {
        "key": "pushover_user",
        "group": "Avvisi",
        "label": "Utente Pushover (facoltativo)",
        "help": "La chiave utente di Pushover, per le notifiche sul telefono.",
        "type": "text",
        "default": "",
        "danger": 0,
    },
    {
        "key": "pushover_token",
        "group": "Avvisi",
        "label": "Token applicazione Pushover (facoltativo)",
        "help": "Il token dell'applicazione su pushover.net. Con l'utente, accende"
        " le notifiche push.",
        "type": "text",
        "default": "",
        "danger": 0,
    },
    {
        "key": "smtp_host",
        "group": "Avvisi",
        "label": "Server SMTP (facoltativo)",
        "help": "es. smtp.gmail.com. Vuoto: le email restano spente.",
        "type": "text",
        "default": "",
        "danger": 0,
    },
    {
        "key": "smtp_port",
        "group": "Avvisi",
        "label": "Porta SMTP",
        "help": "Di solito 587 (STARTTLS).",
        "type": "number",
        "default": 587,
        "danger": 0,
    },
    {
        "key": "smtp_user",
        "group": "Avvisi",
        "label": "Utente SMTP",
        "help": "Il login, se il server lo chiede.",
        "type": "text",
        "default": "",
        "danger": 0,
    },
    {
        "key": "smtp_password",
        "group": "Avvisi",
        "label": "Password SMTP",
        "help": "La password (o password per app) del login.",
        "type": "text",
        "default": "",
        "danger": 0,
    },
    {
        "key": "smtp_from",
        "group": "Avvisi",
        "label": "Mittente email",
        "help": "L'indirizzo che compare come mittente.",
        "type": "text",
        "default": "",
        "danger": 0,
    },
    {
        "key": "smtp_to",
        "group": "Avvisi",
        "label": "Destinatario email",
        "help": "Chi riceve gli avvisi per posta. Vuoto: le email restano spente.",
        "type": "text",
        "default": "",
        "danger": 0,
    },
    {
        "key": "redazione_pii",
        "group": "Sicurezza",
        "label": "Maschera i dati personali nelle risposte",
        "help": "Acceso: email, carte, IBAN, token e numeri vengono mascherati"
        " quando leggi i messaggi e in tutto ciò che esce verso modelli e servizi esterni.",
        "type": "switch",
        "default": False,
        "danger": 0,
    },
    {
        "key": "embedding_provider",
        "group": "Conoscenza",
        "label": "Modello di embedding (vuoto = locale)",
        "help": "openai (o compatibile) oppure ollama. Vuoto: resta il vettore deterministico.",
        "type": "text",
        "default": "",
        "danger": 0,
    },
    {
        "key": "embedding_model",
        "group": "Conoscenza",
        "label": "Modello di embedding",
        "help": "es. text-embedding-3-small, o nomic-embed-text per Ollama.",
        "type": "text",
        "default": "",
        "danger": 0,
    },
    {
        "key": "embedding_key",
        "group": "Conoscenza",
        "label": "Chiave del servizio di embedding",
        "help": "Serve solo per openai/compatibile.",
        "type": "text",
        "default": "",
        "danger": 0,
    },
    {
        "key": "embedding_base",
        "group": "Conoscenza",
        "label": "Indirizzo del servizio di embedding",
        "help": "es. https://api.openai.com/v1 o http://127.0.0.1:11434.",
        "type": "text",
        "default": "",
        "danger": 0,
    },
    {
        "key": "code_memory_root",
        "group": "Conoscenza",
        "label": "Radice Code Memory",
        "help": "Cartella `pieces/` da (re)indicizzare (es. il repository del"
        " sito, `.../docs/code-memory/pieces`). Vuota: si usa la variabile"
        " d'ambiente RYZHUK_OS_CODE_MEMORY_ROOT; se manca anche quella, le"
        " rotte di Code Memory rispondono con un errore esplicito invece di"
        " indovinare una cartella.",
        "type": "text",
        "default": "",
        "danger": 0,
    },
    {
        "key": "failure_catalog_path",
        "group": "Conoscenza",
        "label": "Catalogo errori e correzioni",
        "help": "File `errors-and-fixes/CATALOG.md` (es. il repository del"
        " sito, `.../docs/errors-and-fixes/CATALOG.md`). Vuoto: si usa la"
        " variabile d'ambiente RYZHUK_OS_FAILURE_CATALOG_PATH; se manca"
        " anche quella, le rotte di Failure Memory rispondono con un errore"
        " esplicito invece di indovinare un file (T-018c2).",
        "type": "text",
        "default": "",
        "danger": 0,
    },
]

SETTINGS_BY_KEY = {row["key"]: row for row in SETTINGS}


def default_of(key: str) -> str:
    capability = BY_KEY.get(key)
    return capability.default if capability else OFF


def global_state(store, key: str) -> str:
    """Lo stato che vale per tutti, se nessuno lo ha cambiato per un agente."""
    value = store.setting("cap." + key)
    return value if value in STATES else default_of(key)


def state(store, agent: dict | None, key: str) -> str:
    """Lo stato per questo agente: il suo se c'e', altrimenti quello globale.

    Un potere non implementato e' spento comunque: il pannello lo dice, e
    nessuno deve poterlo accendere per sbaglio.
    """
    capability = BY_KEY.get(key)
    if capability and not capability.ready:
        return OFF
    if agent:
        wanted = ((agent.get("params") or {}).get("permessi") or {}).get(key)
        if wanted in STATES:
            return wanted
    return global_state(store, key)


def setting(store, key: str):
    """Una manopola, con il suo valore predefinito se non e' stata toccata."""
    row = SETTINGS_BY_KEY.get(key) or {}
    value = store.setting(key)
    if value is None:
        return row.get("default")
    if row.get("type") == "number":
        try:
            return float(value) if isinstance(row.get("default"), float) else int(value)
        except (TypeError, ValueError):
            return row.get("default")
    if row.get("type") == "switch":
        return bool(value)
    return value


# --------------------------------------------------- agente `ryzhuk-assistant`
#
# RFC-008 §5, ultimo paragrafo: «i registri restano due. permissions.py governa
# gli agenti interni di Ryzhuk OS; l'assistente vi e' registrato come agente
# ryzhuk-assistant e l'adattatore sincronizza i suoi livelli dalla matrice qui
# sopra, mai piu' permissivi». L'assistente pero' non nasce dal pannello (nessun
# `add_agent()`, che genera sempre un id casuale): non ha una riga nella tabella
# `agents`. I suoi livelli vivono quindi in una manopola dedicata, con lo STESSO
# schema off/ask/on di ogni altro agente (`agent.params.permessi`), cosi' non
# serve duplicare `state()`/`global_state()` - un agente sintetico con quella
# stessa forma li riusa cosi' come sono.

ASSISTANT_AGENT_ID = "ryzhuk-assistant"
ASSISTANT_AGENT_NAME = "Ryzhuk Assistant"
_ASSISTANT_LEVELS_SETTING = "agent_permessi." + ASSISTANT_AGENT_ID

_STATE_RANK = {value: rank for rank, value in enumerate(STATES)}


def _lower_state(a: str, b: str) -> str:
    return a if _STATE_RANK[a] <= _STATE_RANK[b] else b


def assistant_agent(store) -> dict:
    """L'agente sintetico `ryzhuk-assistant`: stessa forma di un agente vero
    (id/name/params.permessi), cosi' `state()` lo tratta esattamente come ogni
    altro agente - il suo livello per-capacita' vince sul generale allo stesso
    modo, nessuna logica duplicata.

    Revisione Director (B2): l'override per-agente vince SEMPRE sul generale
    dentro `state()`, quindi un valore memorizzato qui ieri resterebbe piu'
    permissivo se oggi il proprietario abbassa il generale. Ogni chiave
    memorizzata viene quindi ricalcolata al suo livello EFFETTIVO =
    min(memorizzato, generale di oggi) prima di uscire da questa funzione, in
    modo che nessun controllo - qui o altrove - possa mai vedere l'assistente
    piu' permissivo del generale corrente, anche senza una nuova sync."""
    return {
        "id": ASSISTANT_AGENT_ID,
        "name": ASSISTANT_AGENT_NAME,
        "params": {"permessi": _effective_levels(store, _ASSISTANT_LEVELS_SETTING)},
    }


def _effective_levels(store, setting_key: str) -> dict[str, str]:
    """Livelli memorizzati di un agente sintetico, ciascuno abbassato al generale di oggi.

    Chiavi sconosciute e stati non validi si scartano; un valore che non e' un dizionario
    (manopola rotta o scritta a mano) vale come nessun livello memorizzato.
    """
    stored = store.setting(setting_key)
    if not isinstance(stored, dict):
        return {}
    effective = {}
    for key, value in stored.items():
        if key not in BY_KEY or value not in STATES:
            continue
        effective[key] = _lower_state(value, state(store, None, key))
    return effective


def assistant_levels(store) -> dict[str, str]:
    """Il livello EFFETTIVO (per-agente se impostato, altrimenti il generale)
    per ogni capacita' di Ryzhuk OS, per l'agente `ryzhuk-assistant` - il tetto
    massimo che l'Adapter deve rispettare (mai superarlo, RFC-008 §5) e la
    risposta di `GET /permissions` dell'Adapter."""
    agent = assistant_agent(store)
    return {c.key: state(store, agent, c.key) for c in CAPABILITIES}


def set_assistant_levels(store, levels: dict[str, str]) -> dict[str, str]:
    """Scrive i livelli per-capacita' dell'agente `ryzhuk-assistant` (solo le
    chiavi valide di `CAPABILITIES`, solo stati validi di `STATES`; le altre
    voci sono ignorate silenziosamente qui - chi chiama, l'Adapter, ha gia'
    filtrato permessi sconosciuti prima di arrivare a questa funzione, che resta
    minima come richiesto). Un valore non in `STATES` toglie l'override
    dell'agente per quella capacita' (torna a seguire il generale). Ritorna i
    livelli effettivi risultanti."""
    stored = store.setting(_ASSISTANT_LEVELS_SETTING)
    own = dict(stored) if isinstance(stored, dict) else {}
    for key, value in levels.items():
        if key not in BY_KEY:
            continue
        if value in STATES:
            own[key] = value
        else:
            own.pop(key, None)
    store.set_setting(_ASSISTANT_LEVELS_SETTING, own)
    return assistant_levels(store)


# --------------------------------------------- gestore `ryzhuk-session-manager`
#
# Spec ambienti e sessioni, sezione 4: il gestore delle sessioni e' un agente
# sintetico come l'assistente (id fisso, niente riga in `agents`), con i suoi
# livelli nella manopola `agent_permessi.ryzhuk-session-manager` e lo stesso
# livello effettivo = min(memorizzato, generale). In piu' ha limiti fissi che
# nessuna manopola alza: niente eliminazioni, niente input ai terminali, niente
# comandi su se stesso; i segreti al massimo come proposta.

MANAGER_AGENT_ID = "ryzhuk-session-manager"
MANAGER_AGENT_NAME = "Gestore delle sessioni"
_MANAGER_LEVELS_SETTING = "agent_permessi." + MANAGER_AGENT_ID

# Tetti fissi per attore: la capacita' non supera mai questo livello, qualunque sia la
# manopola. Il capo non ha tetti (e' lui che approva).
_FIXED_LIMITS: dict[str, dict[str, str]] = {
    "regia": {
        "gestore_controllo": OFF,  # «solo il capo» (spec 5)
        "ambienti_segreti": ASK,  # «chiedi, sempre»
        "fuori_recinto": ASK,  # «chiedi, sempre, a ogni avvio»
    },
    "gestore": {
        "ambienti_elimina": OFF,
        "sessioni_input": OFF,
        "gestore_controllo": OFF,
        "ambienti_segreti": ASK,
        "fuori_recinto": ASK,
    },
}


def _apply_limits(store, agent: dict, limits: dict[str, str]) -> dict:
    """L'agente con i tetti fissi scritti nei suoi livelli, cosi' `state()` li rispetta."""
    levels = dict((agent.get("params") or {}).get("permessi") or {})
    for key, ceiling in limits.items():
        levels[key] = _lower_state(state(store, agent, key), ceiling)
    return {**agent, "params": {**(agent.get("params") or {}), "permessi": levels}}


def manager_agent(store) -> dict:
    """L'agente sintetico del gestore: livelli effettivi e tetti fissi gia' applicati."""
    agent = {
        "id": MANAGER_AGENT_ID,
        "name": MANAGER_AGENT_NAME,
        "params": {"permessi": _effective_levels(store, _MANAGER_LEVELS_SETTING)},
    }
    return _apply_limits(store, agent, _FIXED_LIMITS["gestore"])


# ------------------------------------------------------------------ authorize
#
# Spec ambienti e sessioni, sezione 4: tre attori, tre strade. Ogni servizio di
# ambienti e sessioni chiama `authorize` come prima istruzione.
#   capo     nessun Gate (e' lui che approva): scrive il registro e basta;
#   regia    freno e pausa (tranne lettura, stop e congela), poi sempre `Gate.check` con i
#            livelli di `assistant_agent` e i tetti fissi; ogni riga ha attore «regia»;
#   gestore  mai `Gate.check` ne' `Gate.ask`: freno e pausa, poi `Gate.allows`;
#            «chiedi» diventa una proposta (`ProposalRequired`), mai un'attesa.
# Il dettaglio va redatto da chi chiama, come per `Gate.check`.

ACTOR_KINDS = ("capo", "regia", "gestore")


@dataclass(frozen=True)
class Actor:
    """Chi chiede l'azione. Un attore sconosciuto non nasce."""

    kind: str

    def __post_init__(self) -> None:
        if self.kind not in ACTOR_KINDS:
            raise ValueError("attore sconosciuto: servono capo, regia o gestore")


class ProposalRequired(Exception):
    """Il gestore non decide da solo: l'azione diventa una proposta per il capo."""

    def __init__(self, capability: str, detail: str, agent: dict) -> None:
        self.capability = capability
        self.detail = detail
        self.agent = agent
        super().__init__(f"«{_label(capability)}»: il gestore propone, decide il capo")


# Con il freno generale o la pausa S14b la regia puo' ancora guardare e fermare (spec 6.1, 7
# e criterio 35); ogni altra azione e' bloccata. `sessioni_congela` resta bloccata perche'
# comprende scongela, che farebbe ripartire processi (si separano in AS6). La ripresa passa da
# `sessioni_controllo`: il servizio delle sessioni la blocca con `Gate.may_start` (AS4a).
_BRAKE_FREE = frozenset(
    {
        "ambienti_lettura",
        "sessioni_lettura",
        "gestore_lettura",
        "sessioni_controllo",
    }
)


def _stopped(gate, agent_id: str) -> str:
    """Il motivo del fermo (freno generale o pausa dell'agente), oppure vuoto."""
    if gate.paused():
        return "il freno e' tirato dal pannello"
    agent_paused = getattr(gate, "agent_paused", None)
    if agent_paused is not None and agent_paused(agent_id):
        if agent_id == MANAGER_AGENT_ID:
            return "il gestore e' in pausa"
        return "la regia e' in pausa"
    return ""


def _label(key: str) -> str:
    capability = BY_KEY.get(key)
    return capability.label if capability else key


def authorize(store, gate, actor: Actor | None, capability: str, detail: str = "") -> None:
    """Lascia passare l'azione, oppure alza `Denied` (o `ProposalRequired` per il gestore).

    Scrive sempre una riga nel registro firmato, anche per i rifiuti.
    """
    from .gate import Denied  # gate importa questo modulo: import tardivo

    detail = "" if detail is None else str(detail)
    key = capability if isinstance(capability, str) else ""
    kind = actor.kind if isinstance(actor, Actor) else ""
    agent: dict | None = None
    if kind == "regia":
        agent = _apply_limits(store, assistant_agent(store), _FIXED_LIMITS["regia"])
    elif kind == "gestore":
        agent = manager_agent(store)
    ledger_actor = kind or "sconosciuto"

    def refuse(why: str) -> Denied:
        store.note_action(key or "(nessuna)", "rifiutato", agent, detail, why, actor=ledger_actor)
        return Denied(f"«{_label(key)}» non e' concesso: {why}")

    if not kind:
        raise refuse("attore sconosciuto")
    known = BY_KEY.get(key)
    if known is None:
        raise refuse("capacita' sconosciuta")
    if not known.ready:
        raise refuse(known.why or "non ancora disponibile")

    if kind == "capo":
        store.note_action(key, "fatto", None, detail, actor="capo")
        return

    ceiling = _FIXED_LIMITS[kind].get(key)
    if ceiling == OFF:
        raise refuse("questa azione non e' concessa a " + kind)

    if kind == "regia":
        if key not in _BRAKE_FREE:
            stopped = _stopped(gate, ASSISTANT_AGENT_ID)
            if stopped:
                raise refuse(stopped)
        gate.check(agent, key, detail, actor="regia")
        return

    stopped = _stopped(gate, MANAGER_AGENT_ID)
    if stopped:
        raise refuse(stopped)
    level = gate.allows(agent, key)
    level = level if level in STATES else OFF
    if ceiling is not None:
        level = _lower_state(level, ceiling)
    if level == ON:
        store.note_action(key, "fatto", agent, detail, actor="gestore")
        return
    if level == ASK:
        store.note_action(key, "proposta", agent, detail, "decide il capo", actor="gestore")
        raise ProposalRequired(key, detail, agent or {})
    raise refuse("il permesso e' spento nel pannello")


def panel(store, agents: list[dict]) -> dict:
    """Tutto quello che il pannello deve mostrare, gia' pronto da disegnare."""
    return {
        "capabilities": [c.as_dict() for c in CAPABILITIES],
        "settings": [{**row, "value": setting(store, row["key"])} for row in SETTINGS],
        "global": {c.key: global_state(store, c.key) for c in CAPABILITIES},
        "agents": [
            {
                "id": agent["id"],
                "name": agent["name"],
                "states": {c.key: state(store, agent, c.key) for c in CAPABILITIES},
                "own": ((agent.get("params") or {}).get("permessi") or {}),
            }
            for agent in agents
        ],
        "groups": list(dict.fromkeys(c.group for c in CAPABILITIES)),
        "settingGroups": list(dict.fromkeys(r["group"] for r in SETTINGS)),
    }
