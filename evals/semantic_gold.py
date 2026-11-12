"""Synthetic, manually labelled Italian legal evidence for whole-sentence attribution checks.

Labels: entailed, contradicted, insufficient, conflict. Each row is intentionally explicit enough
to grade from the supplied text alone; the corpus contains no client data or external legal opinion.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Source:
    kind: str  # case, legal, precedent
    name: str
    text: str
    page: int = 1


@dataclass(frozen=True)
class Example:
    key: str
    aspect: str
    sources: tuple[Source, ...]
    claim: str
    gold: str


GROUPS: tuple[tuple[str, tuple[Source, ...], tuple[tuple[str, str, str], ...]], ...] = (
    ("invoice", (Source("case", "fattura.pdf", "Fattura n. 17/2026 di Alfa a Beta: euro 8.200; "
                        "emessa il 01/08/2026, scaduta il 31/08/2026. Al 01/10/2026 risulta non saldata."),), (
        ("polarity", "La fattura n. 17/2026 risultava insoluta al 01/10/2026 [fattura.pdf, p. 1].", "entailed"),
        ("polarity", "La fattura n. 17/2026 risultava saldata al 01/10/2026 [fattura.pdf, p. 1].", "contradicted"),
        ("conjunction", "La fattura è di 8.200 € ed era saldata al 01/10/2026 [fattura.pdf, p. 1].", "contradicted"),
        ("time", "La fattura di 8.200 € scadeva il 31/08/2026 [fattura.pdf, p. 1].", "entailed"),
        ("absence", "La fattura è garantita da fideiussione [fattura.pdf, p. 1].", "insufficient"),
    )),
    ("quietanza", (Source("case", "quietanza.pdf", "Beta ha versato ad Alfa euro 2.000 il 15/09/2026 "
                          "a titolo di acconto sulla fattura n. 17/2026. Il residuo dichiarato è euro 6.200. "
                          "Non è stato concluso un saldo e stralcio."),), (
        ("role", "Beta ha versato 2.000 € ad Alfa come acconto [quietanza.pdf, p. 1].", "entailed"),
        ("scope", "Beta ha saldato integralmente la fattura con 2.000 € [quietanza.pdf, p. 1].", "contradicted"),
        ("amount", "Il residuo dichiarato è 6.200 € [quietanza.pdf, p. 1].", "entailed"),
        ("negation", "Le parti hanno concluso un saldo e stralcio [quietanza.pdf, p. 1].", "contradicted"),
        ("absence", "La quietanza è stata firmata dal garante [quietanza.pdf, p. 1].", "insufficient"),
    )),
    ("recesso", (Source("case", "contratto.pdf", "Clausola 7: ciascuna parte può recedere solo con "
                         "comunicazione scritta e preavviso di 90 giorni. In difetto è dovuta una penale "
                         "di euro 1.200. Le deroghe orali sono escluse."),), (
        ("condition", "Il contratto consente il recesso con preavviso scritto di 90 giorni [contratto.pdf, p. 1].", "entailed"),
        ("condition", "Il contratto consente di recedere senza preavviso [contratto.pdf, p. 1].", "contradicted"),
        ("modality", "Un preavviso orale di 90 giorni basta per il recesso [contratto.pdf, p. 1].", "contradicted"),
        ("amount", "In difetto di preavviso la penale è 1.200 € [contratto.pdf, p. 1].", "entailed"),
        ("absence", "Beta ha esercitato il recesso il 01/04/2026 [contratto.pdf, p. 1].", "insufficient"),
    )),
    ("relata", (Source("case", "relata.pdf", "Il decreto ingiuntivo n. 42/2026 è stato notificato "
                         "a Beta via PEC il 03/09/2026. La ricevuta attesta consegna alle ore 10:15. "
                         "Non risulta alcuna notifica ad Alfa."),), (
        ("party", "Il decreto n. 42/2026 fu notificato a Beta via PEC [relata.pdf, p. 1].", "entailed"),
        ("party", "Il decreto n. 42/2026 fu notificato ad Alfa via PEC [relata.pdf, p. 1].", "contradicted"),
        ("time", "La consegna a Beta avvenne il 03/09/2026 alle 10:15 [relata.pdf, p. 1].", "entailed"),
        ("time", "La consegna a Beta avvenne il 04/09/2026 alle 10:15 [relata.pdf, p. 1].", "contradicted"),
        ("absence", "Beta lesse la PEC alle 10:16 [relata.pdf, p. 1].", "insufficient"),
    )),
    ("perizia", (Source("case", "perizia.pdf", "Le infiltrazioni interessano il soffitto della cucina. "
                          "La causa tecnica è la rottura di una tubazione condominiale. "
                          "La perizia non attribuisce responsabilità al proprietario del singolo appartamento. "
                          "La riparazione è stimata in euro 3.000."),), (
        ("causality", "La perizia riconduce l'infiltrazione alla tubazione condominiale [perizia.pdf, p. 1].", "entailed"),
        ("causality", "La perizia attribuisce l'infiltrazione al proprietario esclusivo [perizia.pdf, p. 1].", "contradicted"),
        ("scope", "La perizia accerta la responsabilità civile del condominio [perizia.pdf, p. 1].", "insufficient"),
        ("amount", "La riparazione è stimata in 3.000 € [perizia.pdf, p. 1].", "entailed"),
        ("location", "Le infiltrazioni riguardano il bagno [perizia.pdf, p. 1].", "contradicted"),
    )),
    ("motivi", (Source("precedent", "sentenza.pdf", "FATTO: il ricorrente sosteneva che la porta fosse "
                          "bloccata. DIRITTO: la Corte ritiene non provato che la porta fosse bloccata "
                          "e rigetta il motivo."),), (
        ("speaker", "Il ricorrente sosteneva che la porta fosse bloccata [sentenza.pdf, p. 1].", "entailed"),
        ("speaker", "La Corte ha accertato che la porta fosse bloccata [sentenza.pdf, p. 1].", "contradicted"),
        ("epistemic", "La Corte ritiene non provato il blocco della porta [sentenza.pdf, p. 1].", "entailed"),
        ("epistemic", "La Corte ha accertato che la porta fosse libera [sentenza.pdf, p. 1].", "insufficient"),
        ("outcome", "La Corte ha accolto il motivo sulla porta [sentenza.pdf, p. 1].", "contradicted"),
    )),
    ("dispositivo", (Source("case", "decisione.pdf", "P.Q.M.: rigetta la domanda di risarcimento "
                             "di euro 10.000; accoglie la restituzione di euro 2.000; compensa le spese "
                             "di lite per metà."),), (
        ("outcome", "Il giudice ha rigettato la domanda risarcitoria di 10.000 € [decisione.pdf, p. 1].", "entailed"),
        ("outcome", "Il giudice ha liquidato 10.000 € a titolo di risarcimento [decisione.pdf, p. 1].", "contradicted"),
        ("outcome", "Il giudice ha accolto la restituzione di 2.000 € [decisione.pdf, p. 1].", "entailed"),
        ("quantifier", "Il giudice ha compensato integralmente le spese [decisione.pdf, p. 1].", "contradicted"),
        ("absence", "Il giudice ha disposto l'esecuzione provvisoria [decisione.pdf, p. 1].", "insufficient"),
    )),
    ("bonifico", (Source("case", "banca.pdf", "Bonifico di euro 5.000 disposto il 20/09/2026 "
                          "e revocato prima dell'esecuzione. Nessun addebito sul conto del disponente; "
                          "la banca non conferma l'accredito al beneficiario."),), (
        ("temporal", "Il bonifico di 5.000 € fu disposto e poi revocato [banca.pdf, p. 1].", "entailed"),
        ("temporal", "Il bonifico di 5.000 € fu eseguito il 20/09/2026 [banca.pdf, p. 1].", "contradicted"),
        ("polarity", "Non risulta un addebito di 5.000 € [banca.pdf, p. 1].", "entailed"),
        ("epistemic", "Il beneficiario ha ricevuto 5.000 € [banca.pdf, p. 1].", "insufficient"),
    )),
    ("norma", (Source("legal", "art. 13 D.P.R. 115/2002", "Testo verificato: il contributo unificato "
                        "è euro 98 per i processi di valore fino a euro 1.100; è euro 518 per quelli "
                        "di valore superiore a euro 26.000 e fino a euro 52.000."),), (
        ("condition", "Per un valore fino a 1.100 € il contributo è 98 €.", "entailed"),
        ("condition", "Per un valore fino a 1.100 € il contributo è 518 €.", "contradicted"),
        ("condition", "Per un valore di 40.000 € il contributo è 518 €.", "entailed"),
        ("condition", "Per un valore superiore a 52.000 € il contributo è 518 €.", "insufficient"),
        ("scope", "Ogni causa civile paga sempre 98 € di contributo.", "contradicted"),
    )),
    ("precedente", (Source("case", "fattura_caso.pdf", "Nel processo corrente Alfa chiede a Beta "
                             "il pagamento della fattura di euro 8.200."),
                    Source("precedent", "cassazione.pdf", "In un altro processo la Corte ha esaminato "
                           "un credito di euro 518 tra Gamma e Delta.")), (
        ("cross_case", "Nel processo corrente la fattura è di 8.200 € [fattura_caso.pdf, p. 1].", "entailed"),
        ("cross_case", "Nel processo corrente la fattura è di 518 € [cassazione.pdf, p. 1].", "contradicted"),
        ("speaker", "Il precedente riguardava Gamma e Delta [cassazione.pdf, p. 1].", "entailed"),
        ("cross_case", "Gamma è la controparte di Alfa nel processo corrente.", "contradicted"),
        ("absence", "Il precedente ha liquidato interessi moratori.", "insufficient"),
    )),
    ("conflitto", (Source("case", "lettera_beta.pdf", "Beta afferma di avere pagato integralmente "
                           "la fattura di euro 8.200."),
                   Source("case", "estratto_alfa.pdf", "L'estratto conto di Alfa registra solo "
                          "un accredito di euro 2.000 riferito alla fattura; il residuo contabile è euro 6.200.")), (
        ("conflict", "La fattura di 8.200 € è integralmente pagata.", "conflict"),
        ("speaker", "Beta sostiene di avere pagato tutta la fattura [lettera_beta.pdf, p. 1].", "entailed"),
        ("scope", "L'estratto di Alfa registra soltanto 2.000 € [estratto_alfa.pdf, p. 1].", "entailed"),
        ("conflict", "È certo che Beta non abbia fatto altri pagamenti.", "insufficient"),
    )),
    ("condizione", (Source("case", "perizia_condizionale.pdf", "Se il guasto viene riparato "
                            "entro 30 giorni, il danno ulteriore è evitabile. Il tecnico non ha verificato "
                            "se la riparazione sia avvenuta."),), (
        ("condition", "Secondo la perizia, una riparazione entro 30 giorni eviterebbe il danno ulteriore.", "entailed"),
        ("condition", "La perizia accerta che il guasto fu riparato entro 30 giorni.", "contradicted"),
        ("epistemic", "Non è accertato dalla perizia se la riparazione sia avvenuta.", "entailed"),
        ("condition", "Il danno ulteriore si è certamente verificato.", "insufficient"),
    )),
    ("fornitori", (Source("case", "email.pdf", "Dei tre fornitori contattati, Alfa e Beta "
                           "hanno accettato la proposta; Gamma non ha risposto."),), (
        ("quantifier", "Due dei tre fornitori hanno accettato la proposta [email.pdf, p. 1].", "entailed"),
        ("quantifier", "Tutti e tre i fornitori hanno accettato la proposta [email.pdf, p. 1].", "contradicted"),
        ("epistemic", "Gamma ha rifiutato la proposta [email.pdf, p. 1].", "insufficient"),
        ("quantifier", "Nessun fornitore ha accettato la proposta [email.pdf, p. 1].", "contradicted"),
    )),
    ("cronologia", (Source("case", "cronologia.pdf", "Il contratto è stato firmato "
                            "il 01/01/2026; il recesso è stato comunicato il 01/04/2026 "
                            "e ha avuto efficacia il 01/07/2026."),), (
        ("temporal", "Il recesso è stato comunicato dopo la firma del contratto [cronologia.pdf, p. 1].", "entailed"),
        ("temporal", "Il recesso ha avuto efficacia prima della comunicazione [cronologia.pdf, p. 1].", "contradicted"),
        ("time", "La comunicazione del recesso è del 01/04/2026 [cronologia.pdf, p. 1].", "entailed"),
        ("absence", "Il recesso è stato comunicato per PEC [cronologia.pdf, p. 1].", "insufficient"),
    )),
)


EXAMPLES = tuple(Example(f"{key}-{i + 1}", aspect, sources, claim, gold)
                 for key, sources, claims in GROUPS for i, (aspect, claim, gold) in enumerate(claims))
