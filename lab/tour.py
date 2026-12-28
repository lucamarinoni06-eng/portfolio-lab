"""Tour guidato: una finestra con i passi principali, immagini e frecce per muoversi tra le funzioni."""
from pathlib import Path

import streamlit as st

from lab.i18n import get_lang, tr

ASSETS = Path(__file__).resolve().parent.parent / "assets"

# page = voce del menu a cui il passo rimanda (None = nessuna)
STEPS = [
    {"title": "Benvenuto in Portfolio Lab", "img": "00_intro.png", "page": None,
     "what": "Uno strumento per costruire e tenere sotto controllo un portafoglio: quanto vale, quanto rischia, cosa conviene fare.",
     "how": ["Scorri i passi con le frecce: in due minuti vedi dove si trova ogni funzione.",
             "Puoi riaprire questo tour in qualsiasi momento dal pulsante «Tour guidato» in Panoramica.",
             "Strumento didattico: non è consulenza finanziaria."]},
    {"title": "1 · Scegli da dove partire", "img": "01_fonte.png", "page": "Panoramica",
     "what": "Tutto parte dalla fonte del portafoglio.",
     "how": ["**Demo completa:** un portafoglio di esempio con ETF, fondi e azioni, per provare ogni funzione.",
             "**Il mio portafoglio:** scrivi tu i ticker e i valori (in fondo alla Panoramica).",
             "**Carica file:** Excel o CSV del broker. Intestazioni e titoli vengono riconosciuti da soli e i ticker sbagliati corretti.",
             "Usa solo dati di prova o anonimizzati: niente clienti reali."]},
    {"title": "2 · Panoramica: cosa richiede attenzione", "img": "02_panoramica.png", "page": "Panoramica",
     "what": "La schermata iniziale mostra solo ciò che conta.",
     "how": ["**Richiede attenzione:** pesi lontani dal target, cali forti, troppa concentrazione. Il resto è sotto «Per informazione».",
             "**Personalizza:** scegli indicatori, grafici, avvisi e soglie.",
             "In fondo trovi la tabella delle posizioni, dove aggiungi, modifichi o rimuovi gli asset."]},
    {"title": "3 · Operazioni", "img": "03_operazioni.png", "page": "Operazioni",
     "what": "Il registro dei tuoi acquisti e vendite.",
     "how": ["Calcola prezzo medio di carico e profitto realizzato e non.",
             "Importa le operazioni dal broker o inseriscile a mano.",
             "Può aggiornare il portafoglio e ricostruire lo storico dal registro."]},
    {"title": "4 · Storico", "img": "04_storico.png", "page": "Storico",
     "what": "Come cresce il valore nel tempo.",
     "how": ["Registra uno snapshot ogni tanto, anche solo data e valore.",
             "Separa i tuoi versamenti dal rendimento del mercato (TWR) e calcola il rendimento annuo (XIRR)."]},
    {"title": "5 · Ribilanciamento", "img": "05_ribilanciamento.png", "page": "Ribilanciamento del Portafoglio",
     "what": "Confronta i pesi attuali con i tuoi obiettivi.",
     "how": ["Imposta i target di allocazione.",
             "Ottieni un piano di ordini con quote intere, commissioni e imposta stimata.",
             "«Solo acquisti» riequilibra usando soltanto la liquidità, senza vendere."]},
    {"title": "6 · Analisi e rischio", "img": "06_rischio.png", "page": "Analisi & Rischio",
     "what": "Quanto ha reso e quanto ha oscillato il portafoglio.",
     "how": ["Volatilità, perdita massima, VaR e Sharpe, con spiegazione al passaggio del mouse.",
             "Rendimenti mensili e annuali, contributo di ogni titolo e confronto con il benchmark."]},
    {"title": "7 · Correlazione", "img": "07_correlazione.png", "page": "Dati & Correlazione",
     "what": "Quanto si muovono insieme i tuoi asset.",
     "how": ["Meno si assomigliano, meglio è diversificato il portafoglio.",
             "La correlazione cambia nel tempo: guarda anche la coppia più legata."]},
    {"title": "8 · Frontiera efficiente", "img": "08_frontiera.png", "page": "Frontiera Efficiente",
     "what": "Le combinazioni di pesi con il miglior rapporto rischio/rendimento tra gli asset che hai già.",
     "how": ["Confronta il tuo portafoglio con quello a Sharpe massimo e a rischio minimo.",
             "Si basa sul passato: è un riferimento, non una previsione."]},
    {"title": "9 · Screener", "img": "09_screener.png", "page": "Screener Portafoglio",
     "what": "Come è composto davvero il portafoglio.",
     "how": ["Esposizione per categoria, tipo di strumento e area geografica.",
             "La mappa guarda anche dentro ETF e fondi (stime). Puoi scrivere le tue categorie."]},
    {"title": "10 · Overlap ETF", "img": "10_overlap.png", "page": "Sovrapposizione ETF",
     "what": "Quanto le posizioni principali dei tuoi fondi si ripetono.",
     "how": ["Aggiungi anche ETF che non possiedi, per verificare la sovrapposizione prima di comprarli.",
             "Yahoo pubblica di solito solo le prime 10 posizioni: è un indizio, non una certezza."]},
    {"title": "11 · Backtest e stress test", "img": "11_backtest.png", "page": "Test del portafoglio",
     "what": "Simulazioni che includono flussi, cambio, tasse e costi.",
     "how": ["**Backtest:** come sarebbe andata nel passato, separando l'effetto di ogni voce.",
             "**Stress test e Monte Carlo:** scenari di crisi e percorsi casuali futuri.",
             "Sono stime sul passato: non garantiscono risultati futuri."]},
    {"title": "12 · Piano di accumulo", "img": "12_pac.png", "page": "Piano di Accumulo (PAC)",
     "what": "Simula versamenti periodici sul tuo portafoglio.",
     "how": ["Scegli importo e durata e guarda l'andamento storico e la proiezione futura."]},
    {"title": "13 · Report e backup", "img": "13_report.png", "page": "Panoramica",
     "what": "Porta con te i risultati.",
     "how": ["**Report PDF** in Panoramica: sintesi del periodo, avvisi, grafici e posizioni.",
             "**Backup** nella barra laterale: online i dati restano solo nella tua sessione, quindi scaricalo prima di chiudere la pagina e ricaricalo alla prossima visita."]},
]


def _tour_body(go_to):
    i = int(st.session_state.get("_tour_step", 0))
    i = max(0, min(i, len(STEPS) - 1))
    step = STEPS[i]
    st.progress((i + 1) / len(STEPS), text=tr(f"Passo {i + 1} di {len(STEPS)}"))
    def move(d):
        st.session_state["_tour_step"] = max(0, min(len(STEPS) - 1, int(st.session_state.get("_tour_step", 0)) + d))

    c1, c2, c3 = st.columns([1, 1, 1.4], vertical_alignment="center")
    c1.button("Indietro", key="tour_prev", icon=":material/arrow_back:", width="stretch", disabled=i == 0, on_click=move, args=(-1,))
    if i < len(STEPS) - 1:
        c2.button("Avanti", key="tour_next", icon=":material/arrow_forward:", icon_position="right", type="primary",
                  width="stretch", on_click=move, args=(1,))
    else:
        if c2.button("Fine", key="tour_end", type="primary", width="stretch"):
            st.session_state["_tour_step"] = 0
            st.rerun()
    if step["page"]:
        if c3.button("Vai a questa pagina", key="tour_go", icon=":material/open_in_new:", width="stretch"):
            go_to(step["page"])
            st.rerun()

    st.markdown(f"### {step['title']}")
    img = ASSETS / ("tour_en" if get_lang() == "en" else "tour") / step["img"]
    if not img.exists():
        img = ASSETS / "tour" / step["img"]
    if img.exists():
        st.image(str(img), width="stretch")
    st.markdown(step["what"])
    for line in step["how"]:
        st.markdown(f"- {line}")


def open_tour(go_to, start=0):
    st.session_state["_tour_step"] = start
    st.dialog(tr("Tour di Portfolio Lab"), width="large")(_tour_body)(go_to)
