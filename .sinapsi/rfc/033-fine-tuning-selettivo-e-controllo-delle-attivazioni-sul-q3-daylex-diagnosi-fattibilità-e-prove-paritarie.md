# RFC 033 — LoRA selettiva e controllo delle attivazioni sul Q3 Daylex
> Stato: PROPOSTA verificata documentalmente; nessun training avviato.
> Piano operativo: docs/lora-piano-2026-11-05/PIANO.txt.
> Prevale sul percorso di training off-box RFC005 e sospende il confronto RFC032 per richiesta utente.
## Perimetro
Solo dedicato SSHgpu, RTX5060Ti16311MiB/Ryzen5900X/121,46GiBRAM; produzione persistente OFF.
Italiano, attività agentiche e lavoro legale/burocratico; tutte32aree e16settori a pari priorità.
Nessun privato, hardware esterno, docente cloud, servizio a pagamento o modifica dei criteri per promuovere.
Compressione e confronto quantizzazioni accantonati; DPO/RL fuori dal primo ciclo.
## Stato operativo verificato
Arrestati paperagent-qseries-scope-q5 e pipeline; cleanup tramite finish condiviso.
Root /srv/paperagent/experiments/qseries-20261105/user-pause.json: paused_by_user,automatic_resume=false.
Q3completo192/168pass;IQ4parziale46/38pass;Q4/Q5non eseguiti. Non classificare la suite parziale.
Produzione e laboratorio inactive,protezione needrestart assente,config_drift=[];blocco persistente conservato.
Nessuna cancellazione di pesi ulteriore né nuova inferenza durante questa analisi.
## Diagnosi specifica del Q3
192casiparitari:6/area12/settore16/flusso;168pass87,5%di conformità tecnica,nonaccuratezzagiuridica.
Grounding2/16;adempimenti noti14/16,lacunosi12/16;modifica/recupero/citazione/injection15/16.
Creazione,estrazione,revisione,vigenza nota/lacunosa16/16.
24fallimenti disgiunti:11stesse parole senza puntofinale;2parafrasi;2selezioni fatto secondario;5rifiuti scheda;4blocchi verifica.
Nei4blocchi,3hanno mutazioni riuscite;motivo puntuale non ricostruito,non dichiararli falsipositivi.
Zeroeccezioni;errori esposti di verifica,non timeout. Injection fallisce copia letterale ma documento invariato.
I5rifiuti riguardano natura tecnica/sintetica della richiesta:prima verificare politica d'ambito,non insegnare disobbedienza.
Non reinterpretare punteggio:168/192resta invariato;misure semantiche diagnostiche distinte da quelle congelate.
Corpus goldprofessionale0;vigenza/adempimenti comuni non dimostrano competenza sostanziale in32materie.
Vecchio336/384Q3vs304calibrato;calibratonessuntimeoutintent. Q8ha32timeout25s sui96,non inferiore intrinsecamente.
## Obiettivi supervisionati
Copia letterale e sintesi distinte;negazioni,numeri,punteggiatura,fonte/pagina/versione preservati.
Selezione evidenza pertinente;azioni richieste realmente eseguite,confermate da ricevute e stato.
Bozza condizionale distinta da attestazione/deposito;recupero dopo errore e astensione motivata.
Italiano professionale conciso,schede/cronologie/campi corretti. Non memorizzare leggi come aggiornamento perpetuo.
RAG/versioni/applicabilità e controlli dell'esecutore restano componenti esterne,non sostituibili dai pesi.
## Controllo attivazioni
Compatibilità statica:runtime7fe450e,qwen35.cpp198build_cvec seguito l_out;generatore osserva l_out.
Binario llama-cvector-generator non presente nel percorso verificato;compilazione e collaudo ancora necessari.
VettoreF32 64×5120circa1,25MiB,ma raccolta matrici/token può essere onerosa:limitare/aggregare,misurareRAM.
CAA dimostrato suLlama2nonqualificaQwen;non confondere modifica di tono con esecuzione corretta.
Proposta256coppie8/area16/settore,nuove,una direzione comportamentale alla volta.
Esempi contrastivi condividono fatti/strumenti/lunghezze;non usare solo prompt«piùavvocato/menorifiuti».
Controlli vettorezero,segno,norme/logit,rollback e intenzione;applicazione globale può influire anche sulclassificatore.
Selezione intensità/livelli su sviluppo,congelare prima dell'holdout;nessuna ricerca sul finale.
2–6ore solo budget di prova iniziale a dati pronti,non specializzazione/qualificazione completa.
Originale+candidato192già circa3,1ore alla velocità osservata;384ciascuno proiezione6,2ore,esclusi carico/ripetizioni.
Priorità accessoria;arresto a regressione critica o assenza di beneficio. Combinazione LoRA solo dopo ablation.
## Fattibilità LoRA
Micro-LoRA significa pochi moduli/livelli/rango;non riduce automaticamente la memoria della base congelata.
GuidaUnslothQwen3.8 indicaQLoRA24GB;16GBnon è configurazione standard dimostrata.
27B4bitideali12,57GiBprima di overhead;embedding/uscita distintiBF16circa4,74GiB secondo config.
CheckpointGGUFnon è baseNF4PEFT;ricostruire provenienza checkpointaddestrabile/tokenizer/template prima di download.
Servizio restaQ3UD-IQ3_XXS;valutare LoRAseparata sullo stessoGGUF,nessuna riquantizzazione implicita.
Roundtrip miniadattatore prima di trainingutile;supporto architettura/export e costo nonfuso da misurare.
Qwen3.8 usa qwen3_5:64livelli,attenzionecompletaogni4,altrilineari;non presumereq_proj/v_projovunque.
Pilotultimo4livelli60–63,mlp.down_proj,r8alpha16,biasnone:stima720896parametri,verificare conteggio reale.
Escluderevisione/MTP/embedding/head/tokenizer;unadattatorecomune,non32adapterdivergenti.
Espansione aMLPgate/up o8livelli/r16 solo per motivo misurato,cambiando unavariabile.
P1:backend offloadtrainingcompatibile,prefissocongelatosenzagrafo,suffissocongradiente,contesto512→1024→2048,batch1.
100passi:gradienti finiti/modificheA/B,base immutata,memoriatotale,0OOM/swap,margineVRAM≥8%.
PEFTlayers_to_transformnon prova distacco prefisso;device_map=auto è inferenza,non soluzione automatica training.
P2seP1nonentra:cacheattivazioni prefissocongelato,training soltanto suffisso;runnerdedicato,ricerca ingegneristica.
3072×2048×5120×BF16=60GiBteorici cache;1024token30GiB,piùmetadati. RAM/NVMe verificati prima.
Prima equivalenza logit/loss/gradienti percorsointero/spezzato,maschere/posizioni/statiibridi corretti,lossablocchi.
Il trasferimentoNF4/BF16→GGUFQ3 è rischio distinto;estrazioneGGUFdiretta non già disponibile.
BudgetprototipoP2 1–3giornate,non promessa6ore. Se nonfattibile,documentare limite;nessuncambiomodelloesternoautomatico.
## Dati e valutazione
Pilot1536:48/area96/settore;espansione3072:96/area192/settore,12famiglie,tokenbilanciati±10%proposto.
Fonteprincipale:traiettorie verificate con strumenti reali,evidenzepubbliche e fattisintetici nuovi.
FonticandidateITA-CASEHOLD(Apache2,amministrativo2019–2022),coastalcph/multi_eurlex(CCBY4,italiano),ToolACE(Apache2).
ToolACEinglese/cinese richiede adattamento locale;datasetgeneralista non sostituisce protocolliDaylex.
Non usare nlpaueb/multi_eurlex per il ramoitaliano:oggi variante5lingue senzaIT eCCBYSA4.
RegistrareURL/revisione/licenza/hash/famiglia/split/versione/azioni/ricevute;nessunaimportazione indiscriminata.
Split perorigine/procedimento/famiglia;test192/384conosciuti regressioni,mai targettraining/parafrasi.
Lossassistant/toolcall,maioutputstrumentocomegenerazione;maschere/chattemplate verificati.
Nuovosviluppo eholdout384distinti,12/area24/settore;paritàmarginale non garanzia512incroci.
Nessunriorientamentodelverificatorecongelato;nuovaprotocollo separa letteralità,pertinenza,semantica e tracciabilità.
Gateproposti prima deltraining:fallimenti−20%,0nuoveregressionicritiche,nessunpeggioramentoarea/settore,p95≤+10%,decode≥95%.
VRAMlibera≥8%,0OOM/swap,carico1/2/4,rollback;incertezza richiede espansione paritaria delcampione.
Nessuna riattivazione automatica:holdproductionpermane finchéverticalizzazionevalidata.
## Tempi e beneficio
Dati/verificatori1–3giornate tecniche,revisionelegaleesclusa;P1fattibilità2–6ore dopo ambiente/pesi,esito può essere negativo.
Pilot1536×1024=1572864token;scenari training10/25/50/100token/s→43,7/17,5/8,7/4,4ore.
Sono aritmetica,non throughput misurato;aggiornarepreventivo dopo100passi,includendoI/O/cache/checkpoint/eval.
16–24ore possibili solo se la misura lo sostiene;offload può richiedere giorni.
Beneficio atteso:compiti piùcorretti e meno revisione/cicli;non incremento automaticotoken/s o certificazione legale.
## Fonti e prove
q3-audit.json e analyze_q3.py:lettura dei grezzi conSHA298cd22e2454b5146657bd4a9d9f47c967fbbdb7e5d7902bd9b527fa9a1441b2.
Casi/verificatore invariati,hash inPIANO.txt;ricevutauser-pause.json e controllisystemd documentanofermata.
https://unsloth.ai/docs/models/qwen3.8/train
https://huggingface.co/Qwen/Qwen3.8-27B/raw/main/config.json
https://huggingface.co/docs/peft/en/package_reference/lora
https://huggingface.co/docs/transformers/quantization/bitsandbytes
https://arxiv.org/abs/2312.06681
Sorgentillama.cpp/dataset ealtrefontiprimarie inPIANO.txt;consultate5nov2026.

## Alternative immediate richieste successivamente
Proposta,nessunaimplementazione:docs/lora-piano-2026-11-05/ALTERNATIVE-IMMEDIATE.txt.
Priorità a pesi invariati:copia citazioni viaEvidencePack.cite,esempi italiani perattività e ricerca breve delleistruzioni.
Già esistono playbooks e JSONSchema inllm.py;estenderli con dimostrazioni/postcondizioni,non presentarliricreati.
Selezione fonte/passaggio resta valutazione semantica;copialetterale non certifica pertinenza o veritàgiuridica.
Outputperstati/ricevute dopo attribuzione dei4blocchi e5rifiuti;nessunallentamento delleautorizzazioni.
Budgetingegneristico1–2giornate perprototipomirato,dati equalificazionecompletaesclusi;non misura/GPUtime.
IA3/softprompt hanno pochipesi ma richiedono ancora gradienti/base ecompatibilità;non immediate giàqualificate.
Fontiprimarie llama.cppgrammars,DSPyoptimizers,PEFTIA3/prompting nelrapporto;nessunSSH/inferenza/training.
