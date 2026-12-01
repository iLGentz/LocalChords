# Decisioni tecniche

Registro delle scelte reversibili prese durante lo sviluppo, con il motivo. Le decisioni di
prodotto e di stack approvate sono in `PIANO.md`.

## Test automatici rimandati (24/11/2026)
Su richiesta, la cartella `tests/` (39 test della fase 1 su database, coda, worker e API) è
stata rimossa: i test si scriveranno ed eseguiranno sul PC con la RTX 3080 Ti. Il codice della
fase 1 è stato verificato con quei test prima della rimozione; dalla fase 2 in poi i
controlli sono solo statici (mypy strict, ruff, `tsc`, build) finché non si riprendono.
La configurazione di pytest in `pyproject.toml` resta pronta.

## Fase 9 — export (24/11/2026)

### Una sola teoria musicale
Gli export di accordi e testo ricevono dal frontend i nomi degli accordi già trasformati
(`labels`: id → nome), più tonalità risultante, capo e note. Così trasposizione,
semplificazione e notazione esistono solo in `frontend/src/lib/music.ts` e il file esportato
coincide con lo schermo. Il backend ricostruisce l'impaginazione: accordi sopra la parola in
cui cadono (dai tempi delle parole), righe di soli accordi per le parti strumentali, titoli
di sezione. Le tab in PDF ricevono le righe già calcolate dal pannello delle tab.

### Formati
- TXT (UTF-8 con BOM, perché il Blocco note di Windows lo apra correttamente),
  ChordPro (`{title}`, `{artist}`, `{key}`, `{capo}`, `{tempo}`, accordi in linea), PDF con
  reportlab (font standard: Helvetica e Courier per l'allineamento in colonna).
- Audio: job `export_audio`. Somma delle tracce con i guadagni del mixer (stessa logica di
  mute e solo del player), velocità e tonalità con Rubber Band (`pedalboard.time_stretch`,
  come da piano), riduzione del livello se il picco supera -0,2 dBFS, WAV 16 bit o MP3 LAME
  320 kbit/s con metadati ID3. File in `data/exports` (svuotabile da Spazio su disco).
- Stem: FLAC originali, singoli o in ZIP non compresso (scritto su disco, poi eliminato).

### Download nella finestra
pywebview blocca i download per impostazione predefinita (`ALLOW_DOWNLOADS = False`):
`app/desktop.py` li abilita. I file finiscono nella cartella Download di Windows (gestione
standard di WebView2). Da verificare sul PC di test anche per i download da blob (export
generati con POST).

### Licenze GPL
pedalboard (Rubber Band) è GPL-3.0, così come la build "essentials" di FFmpeg. Per un uso
personale non cambia nulla; se l'app venisse distribuita a terzi, andrebbero rispettati gli
obblighi della GPL (sorgenti disponibili) oppure sostituiti questi componenti. Annotato nel
README.

### Test
La fase 9 del piano prevede anche pytest, Vitest e Playwright: **rimandati** su richiesta,
come tutti i test, alla verifica sul PC con RTX 3080 Ti.

## Fase 8 — interfaccia (24/11/2026)

### shadcn/ui
Inizializzato con la CLI (`shadcn` 4.23, preset "nova", base Radix, Vite + Tailwind v4).
Modifiche alla configurazione generata:
- `cn` importato da un pacchetto npm chiamato `cn` (non verificato): sostituito con
  l'implementazione standard di shadcn (`clsx` + `tailwind-merge`) in `src/lib/utils.ts`;
- font Geist rimosso: resta Segoe UI Variable / Cascadia Mono, già in Windows;
- `shadcn` spostato tra le dipendenze di sviluppo (serve solo `shadcn/tailwind.css` al build);
- `tsconfig.json` principale con `paths` (la CLI legge lì gli alias; niente `baseUrl`,
  rimosso in TypeScript 7).
Il `Button` dell'app è un adattatore sopra quello di shadcn (stessa API per i componenti
esistenti). Gli altri controlli (select, slider, checkbox) restano nativi: sono già
accessibili da tastiera e lettori di schermo; si potranno sostituire con i componenti
shadcn/Radix senza cambiare il resto.

### Palette e temi
Token della palette (`--ground`, `--surface`, `--raised`, `--line`, `--ink`, `--ink-muted`,
`--brand`, `--on-brand`, `--ok`, `--warn`, `--bad`, `--wave`, `--wave-played`) in `:root`
(chiaro) e `.dark` (scuro, predefinito), mappati sui token di shadcn. L'accento ambra si
chiama ora `brand`, perché in shadcn `accent` è lo sfondo degli elementi in hover. Il testo
su sfondo ambra usa `on-brand` (scuro nel tema scuro, bianco nel chiaro). Contrasti calcolati
e annotati in `index.css` (tutti ≥ 4,5:1). Canvas e SVG leggono le variabili della palette
direttamente (con `@theme inline` le `--color-*` non esistono a runtime). Scelta del tema in
`localStorage` (preferenza per singolo PC), applicata prima del primo render.

### Impaginazione
Tre colonne come nel brief: la colonna destra è dentro la scheda del brano
(`grid-cols-[1fr_22rem]`, sticky); le sezioni del brano compaiono nella colonna sinistra con
un portal. Larghezza minima 1280 px, come da piano (niente layout mobile).

### Accessibilità
Collegamento "Vai al contenuto", `main` focalizzabile, landmark (`header`, `nav`, `main`,
`aside`, `search`), nomi accessibili per i pulsanti con solo un simbolo, niente testo grigio
a opacità ridotta, `prefers-reduced-motion` rispettato.

## Fase 7 — trasposizione, capo, semplificazione, diagrammi, tab (24/11/2026)

### Basic Pitch senza TensorFlow
`basic-pitch` 0.4.0 su Windows con Python 3.12 richiede `tensorflow<2.15.1`, che non esiste
per 3.12. Il wheel ufficiale contiene però il modello ONNX (`nmp.onnx`, 225 KB): in
`app/tabs/basic_pitch.py` inferenza (finestre di 2 s con 30 frame di sovrapposizione) e
creazione delle note (`output_to_notes_polyphonic` con inferenza degli onset e "melodia
trick") sono un porting fedele del codice originale (Apache-2.0, attribuito nel file), con
le stesse costanti e soglie; manca solo il pitch bend. Nomi degli input/output, valori di
`MIDI_OFFSET` e `MAX_FREQ_IDX` letti dal sorgente. Controllo: un La4 sintetico tra 0,5 e
2,5 s viene rilevato come MIDI 69 da 0,49 a 2,50 s. Il modello si scarica al primo uso dal
wheel su PyPI con verifica SHA-256.

### Tab
Corda e tasto con Viterbi sui gruppi di note simultanee (entro 40 ms): costo per spostamento
della mano (più basso dopo una pausa), tasti alti ed estensione delle dita (≤ 4 tasti).
Accordatura standard (chitarra EADGBE, basso EADG), tasti fino al 20. Generazione su
richiesta (servono gli stem). Nell'interfaccia: testo per battuta (16 posizioni), trasposte
nel frontend: stessa corda se possibile, altrimenti la più vicina; "?" se la nota non è
suonabile. Sono **indicative**: il timbro non dice su quale corda è suonata una nota.

### Teoria nel frontend
`frontend/src/lib/music.ts`: ordine semplificazione → trasposizione → capo → notazione.
Grafia con diesis o bemolle in base all'armatura della tonalità risultante (Tonal.js);
notazione numerica rispetto alla tonica; note dell'accordo per il pianoforte con Tonal.js.
Le regole di semplificazione e le relative spiegazioni sono una tabella esplicita (non un
algoritmo opaco), facile da rivedere.

### Diagrammi e capo
chords-db (MIT) caricato su richiesta in un chunk separato (circa 25 KB compressi per
strumento). Per ogni accordo si mostra la diteggiatura più semplice (barré, posizione,
estensione). Il capo suggerito minimizza la somma, pesata per durata, della difficoltà delle
forme, con una piccola penalità per capo alto.

### Persistenza
Trasposizione, capo e semplificazione per brano (colonne esistenti di `songs`); notazione,
strumento e vista compatta come preferenze generali (`user_preferences`, chiavi
`display.*`). Migrazione `0002`: `chord_events.simplify_exempt` (con default lato server,
verificata su un database con accordi esistenti) per "ripristina il singolo accordo";
il cambio passa dalla cronologia, quindi è annullabile.

## Fase 6 — player (24/11/2026)

### Motore Web Audio
`frontend/src/audio/engine.ts`. Grafo: una `AudioBufferSourceNode` per stem → gain →
analyser → somma → SoundTouch → master → analyser → uscita. Il metronomo va direttamente
all'uscita, così non viene trasposto.
- **Tutti gli stem in memoria** (decodificati a 44,1 kHz, ~500 MB per 4 minuti): le sorgenti
  partono con lo stesso `start(when, offset)` e restano allineate a campione. Lo streaming
  progressivo citato tra i rischi del piano non è implementato; da valutare se la RAM risulta
  un problema sui PC "normali".
- Senza stem il player usa il mix completo, con lo stesso motore.

### Velocità e tonalità: @soundtouchjs/audio-worklet
Pacchetto **MPL-2.0** (non LGPL come il vecchio `soundtouchjs`), usato senza modifiche: il
processore è emesso da Vite come file separato. Come raccomanda la libreria, la velocità si
applica con il `playbackRate` delle sorgenti e SoundTouch compensa l'altezza (gli si comunica
lo stesso rate), poi applica i semitoni. Così il time-stretching non va in sottoalimentazione
alle velocità alte. Se l'AudioWorklet non si registra, il player funziona lo stesso ma
velocità e altezza cambiano insieme e la trasposizione è disattivata (segnalato nell'interfaccia).

### Loop e posizione
Loop A/B con `loop/loopStart/loopEnd` nativi delle sorgenti: preciso al campione e uguale
per tutti gli stem. La posizione di ascolto si calcola da `AudioContext.currentTime`
(ancora + tempo trascorso × velocità, ripiegato dentro il loop). Cambiare velocità
riancora il tempo senza riavviare le sorgenti; spostarsi o cambiare il loop le riavvia.

### Metronomo e count-in
Scheduler con lookahead (ogni 25 ms programma i click dei 150 ms successivi) sui beat
dell'analisi, convertiti nel tempo del contesto tenendo conto di velocità e loop. Click
sintetizzati (oscillatore 1600 Hz sul primo battito, 1000 Hz sugli alti). Il count-in usa il
BPM dell'analisi e ritarda l'avvio delle sorgenti.

### Waveform su canvas invece di Wavesurfer
Wavesurfer segue un elemento `<audio>` o un suo player interno; con 6 sorgenti Web Audio
sincronizzate e SoundTouch non c'è un elemento da seguire, e simularne uno sarebbe fragile.
La waveform è disegnata su canvas dai picchi precalcolati (stesso file della fase 3), con
sezioni, loop e cursore; la dipendenza `wavesurfer.js` è stata rimossa.

### Clipping
Picco ≥ 0,999 sul master o su una traccia → spia rossa per 1,5 s. I volumi delle tracce
arrivano al 150%: la somma di più stem può superare 0 dBFS.

### Scorciatoie
Ignorate mentre si scrive in un campo; lo spazio su un pulsante attiva il pulsante.
M e S agiscono sulla traccia selezionata (clic sul nome o tasti 1-6).

### Tipi MIME
Su Windows `mimetypes` legge il registro, e su alcuni sistemi `.js` risulta `text/plain`: il
browser rifiuterebbe i moduli (interfaccia e worklet). `app/api/main.py` fissa i tipi di
`.js`, `.mjs`, `.css`, `.json`, `.svg`, `.wasm`.

## Fase 5 — testi (24/11/2026)

### faster-whisper invece di WhisperX
WhisperX 3.8 richiede `torch~=2.8` (noi 2.14) e pyannote; l'allineamento CTC con wav2vec2
richiederebbe torchaudio, che si ferma alla 2.11 e non ha build per torch 2.14. Installarli
vorrebbe dire due versioni di PyTorch. Scelta: **faster-whisper** (MIT, CTranslate2, senza
PyTorch), che dà i tempi di ogni parola (DTW sull'attenzione), più un allineamento testuale
nostro tra testo di riferimento e parole trascritte. Precisione attesa inferiore a WhisperX
sulle singole parole: va misurata sul PC di test; l'editor permette di correggere.
faster-whisper è una dipendenza base (serve anche senza GPU); su CUDA usa le DLL cuBLAS/cuDNN
incluse in PyTorch CUDA (da verificare sul PC di test).

### Allineamento
- Normalizzazione delle parole (minuscole, senza accenti e punteggiatura), allineamento
  globale (Needleman-Wunsch) con somiglianza di stringa ≥ 0,6 come corrispondenza.
- I tempi per riga di LRCLIB fanno da ancora: una parola trascritta a più di 2 s dalla sua
  riga non viene abbinata.
- Parole non riconosciute: tempi interpolati tra le vicine, in proporzione alla lunghezza;
  ai bordi della riga al massimo 0,6 s per parola (verificato su un esempio sintetico).
- Confidenza della parola = somiglianza × probabilità di Whisper; 0 per i tempi stimati.
- Stati: `aligned`, `line_synced` (solo tempi di riga), `unsynced`, `transcribed` (testo
  ricavato dalla trascrizione), `instrumental` (da LRCLIB), `no_voice`, `model_missing`.

### Pipeline
Il job `lyrics` parte al termine dell'analisi, salvo che il testo sia già stato modificato
(la cronologia ha voci di testo). Non cambia lo stato del brano: accordi e audio restano
utilizzabili mentre i testi vengono elaborati, e un errore del testo non rende il brano
"fallito". Whisper gira in un processo figlio terminabile, come la separazione. Il modello
dipende dal profilo (small / medium / large-v3-turbo) e si scarica solo su richiesta; senza
modello si usano i tempi per riga di LRCLIB.

### Editor e cronologia
- `edit_history` generica: ogni operazione è un aggiornamento di campi (anche creare ed
  eliminare, tramite `is_deleted`), quindi annulla = riapplicare `before`, ripristina =
  riapplicare `after`. Un'operazione utente è un gruppo (es. cambiare il testo di una riga
  ricostruisce le parole: un solo passo da annullare).
- Pronta anche per accordi e sezioni (`chord`, `section`); quando l'analisi rigenera accordi
  e sezioni, la loro cronologia viene rimossa.
- Spostare l'inizio di una riga sposta le sue parole. Cambiare il testo conserva i tempi se il
  numero di parole è uguale, altrimenti li distribuisce nella riga.
- Posizioni spaziate di 1024 per inserire senza rinumerare.
- Tutto ciò che produce il job (anche un testo incollato) è lo stato "originale"; sono
  `user` solo righe e parole aggiunte a mano. "Ripristina originale" elimina queste ultime e
  riporta le altre ai valori originali.

### LRCLIB
User-Agent generico (`LocalChords/<versione>`), nessun dato del PC o dell'utente. Ricerca
esatta (titolo, artista, album, durata), poi ricerca libera filtrata per durata (± 4 s),
preferendo i testi sincronizzati. Errori di rete: si prosegue senza testo di riferimento.

## Fase 4 — separazione, hardware, spazio (24/11/2026)

### audio-separator con PyTorch, non ONNX
Il piano prevede htdemucs_6s in ONNX per il profilo Leggero. Non esiste un export ONNX di
htdemucs verificato (le operazioni STFT/iSTFT sono il punto critico) e il piano stesso chiede
di verificare numericamente ogni conversione prima di renderla predefinita. Scelta:
**audio-separator** (MIT), che esegue sia htdemucs_6s (pesi ufficiali Demucs, PyTorch) sia
BS-RoFormer SW con la stessa interfaccia, con download dei pesi dalle fonti ufficiali. La
conversione in ONNX resta un'ottimizzazione futura, da fare solo dopo il confronto numerico.
Conseguenza: anche il profilo Leggero richiede PyTorch (CPU, ~120 MB di download).

### Runtime come extra esclusivi
`cpu` = torch 2.14 CPU, `nvidia` = torch 2.14 + CUDA 12.6 (indici PyTorch dedicati in
`pyproject.toml`, dichiarati in conflitto tra loro). CUDA 12.6 invece di 13.0 perché
funziona anche con driver NVIDIA meno recenti; la RTX 3080 Ti (Ampere) è supportata da
entrambi. `setup.ps1` rileva la GPU prima di installare le dipendenze e sceglie l'extra.
`audioread` è aggiunto esplicitamente: audio-separator lo usa e librosa 1.0 non lo installa più.

### Processo figlio per la separazione
La separazione gira in `python -m app.separation.runner`: annullare o chiudere l'app termina
subito il processo (le chiamate a torch non sono interrompibili dall'interno), torch non viene
caricato nel worker e un crash per memoria esaurita non abbatte il worker. L'avanzamento viene
dalle barre tqdm su stderr; se non ce ne sono, dal tempo trascorso rispetto alla stima. Per la
sola CPU si imposta `CUDA_VISIBLE_DEVICES=""` nel processo figlio.

### Profili
- **Leggero**: htdemucs_6s su CPU. Sempre disponibile se il runtime è installato.
- **Bilanciato** (DirectML): **non implementato**. `torch-directml` è indietro con le versioni
  di PyTorch e BS-RoFormer non ha un ONNX verificato. Nell'interfaccia il profilo compare
  come non disponibile, con il motivo.
- **Massima qualità**: BS-RoFormer SW su CUDA; richiede GPU NVIDIA con almeno 8 GB e torch
  che veda CUDA (verificato in un sottoprocesso, non con il solo `nvidia-smi`).
- "Automatico" sceglie Massima qualità se disponibile, altrimenti Leggero. Un profilo scelto
  ma non disponibile ricade su Leggero, con una nota.

### Pipeline
import → (separazione automatica, se attiva e il modello è già scaricato) → analisi. Se la
separazione non è possibile l'analisi parte subito sul mix. La separazione manuale accoda poi
una nuova analisi, perché gli accordi usino il mix senza voce e batteria: oggi questo
sostituisce i risultati, quando ci sarà l'editor andrà ristretta agli accordi non modificati.
"Riprova" ripete l'ultimo job fallito (separazione, analisi o import).

### Download dei modelli
Solo su richiesta: dalle impostazioni oppure con "Scarica e separa" nella scheda del brano,
dopo aver mostrato dimensione e licenza. Le dimensioni (53 MB e 668 MB) sono state lette dagli
header HTTP delle fonti il 24/11/2026; quella su disco si misura dopo il download.

### Stime dei tempi
Secondi di calcolo per secondo di audio, per modello e dispositivo, dalle ultime 10 misure
reali; prima della prima misura: htdemucs CPU 1,0, htdemucs CUDA 0,05, RoFormer CUDA 0,15,
RoFormer CPU 6,0. **Valori iniziali da tarare** sul PC di test.

### Spazio su disco
Categorie: audio, stem, waveform, modelli, cache, caricamenti, esportazioni, database. Si
possono svuotare solo le categorie ricostruibili (cache, caricamenti, esportazioni); stem e
modelli si eliminano singolarmente. Il download degli stem come file arriverà con l'export
(fase 9).

## Passaggio a Python 3.12 (24/11/2026, approvato)
Approvato dall'utente dopo la fase 3. numpy 2.5, scipy 1.18 e librosa 1.0 richiedono 3.12 e
i pacchetti dei modelli della fase 4 seguono la stessa strada. `setup.ps1` installa 3.12 in
`.uv\python` e ricrea il venv se l'interprete non corrisponde. `PIANO.md` è aggiornato.

## Fase 3 — analisi (24/11/2026)

### Backend classico (librosa) adesso, modelli neurali con la fase 4
Beat This!, BTC e SongFormer richiedono il download dei pesi "su richiesta, mostrando prima
la dimensione" e la scelta del runtime (ONNX/PyTorch, CPU/GPU): sono parte della gestione dei
modelli della fase 4. In questa fase c'è il backend del profilo Leggero, che funziona su
qualsiasi PC senza scaricare nulla:
- **beat**: `librosa.beat.beat_track`; BPM dalla mediana degli intervalli; confidenza da
  regolarità e forza della pulsazione;
- **downbeat**: in 4/4 si sceglie, tra le 4 fasi, quella con più energia nei bassi (< 200 Hz)
  e più cambi armonici sui beat. Il metro è presunto 4/4 (sarà modificabile nell'editor);
- **accordi**: chroma CQT (36 bin per ottava) della componente armonica (HPSS), mediato per
  beat; 9 qualità (maggiore, minore, 7, maj7, m7, sus4, sus2, dim, aug) per 12 fondamentali,
  bonus se il basso suona la fondamentale, penalità a priori per le qualità complesse;
  Viterbi con probabilità di permanenza 0,82 per beat; rivolto se il basso suona con
  decisione un'altra nota dell'accordo. Accordi salvati con i diesis: la grafia con i bemolle
  e le notazioni si applicano in visualizzazione (fase 7);
- **tonalità**: 0,6 × correlazione con i profili di Krumhansl-Kessler + 0,4 × quota di durata
  degli accordi diatonici; confidenza dal distacco tra prima e seconda candidata;
- **sezioni**: curva di novità di Foote sulla matrice di auto-somiglianza (chroma + MFCC per
  beat), confini distanti almeno 4 battute e agganciati al downbeat, etichette per somiglianza
  armonica, nomi euristici (Intro, Strofa, Ritornello, Bridge, Outro, "Sezione X").

Le costanti (pesi, soglie, probabilità) sono scelte ragionate ma **non tarate su dati**: vanno
verificate su brani reali sul PC di test e, se serve, regolate.

### Pipeline
- Job `analyze` accodato in automatico dalla fase finale dell'import; stato del brano
  `processing` durante l'analisi, `ready` alla fine.
- Fasi con checkpoint: `waveform`, `beats`, `harmony`, `sections`, `save`. I risultati delle
  fasi stanno nel checkpoint (JSON) e solo `save` scrive su DB, sostituendo beat, accordi e
  sezioni in un'unica transazione: un'analisi interrotta non lascia dati a metà.
- Le feature (HPSS, chroma, MFCC, onset) si calcolano una volta e si condividono tra le fasi.
- Gli accordi usano il mix basso + chitarra + piano + altro quando gli stem sono pronti
  (fase 4), altrimenti il mix completo.
- Tempo stimato: secondi di calcolo per secondo di audio per ogni fase, media delle ultime 10
  misure reali (`timing_samples`); prima della prima misura si usano valori prudenti.
- L'annullamento ha effetto tra una fase e l'altra: le chiamate di libreria non sono
  interrompibili.
- "Riprova" su un brano fallito rilancia l'analisi se l'audio normalizzato esiste già,
  altrimenti l'importazione.

### Waveform
Picchi (50 al secondo, 0..1) calcolati a blocchi dal FLAC, in `data/waveforms/<id>/peaks.json`.
Wavesurfer.js li disegna senza decodificare l'audio nel browser, collegato all'elemento
`<audio>`; le sezioni sono regioni colorate non trascinabili (l'editor arriverà dopo).

### Python 3.11 e librerie scientifiche (risolto: passaggio a 3.12, vedi sotto)
Le ultime versioni di numpy (2.5), scipy (1.18) e librosa (1.0) richiedono Python 3.12; con
3.11 uv installa numpy 2.4, scipy 1.17 e librosa 0.11, che vanno bene oggi. Il problema
crescerà con i pacchetti dei modelli (fase 4): **valutare il passaggio a Python 3.12** prima
di quella fase. È un cambio di stack rispetto al piano, quindi va confermato.

## Fase 2 — import (24/11/2026)

### Upload in due passi con anteprima
Il brief chiede l'anteprima dei metadati prima dell'analisi. `POST /api/songs/upload` riceve
il file, lo verifica con ffprobe e restituisce l'anteprima **senza creare il brano**; il file
resta in `data/uploads/<id>/` con un `meta.json`. La conferma (`.../confirm`) crea brano,
asset e job nella stessa transazione. Le anteprime abbandonate si eliminano dopo 24 ore,
all'avvio. Scelta rispetto a "crea subito il brano in bozza": il catalogo non si riempie di
voci mai confermate.

### Corpo grezzo invece di multipart
Il file viaggia come corpo della richiesta (`application/octet-stream`) con il nome
nell'header `X-Filename` (codificato URI). Così il server scrive direttamente su disco
calcolando SHA-256 e dimensione mentre riceve, interrompe appena si supera il limite e non
serve `python-multipart`. Il frontend usa `XMLHttpRequest` per avere l'avanzamento
dell'invio, che `fetch` non espone.

### Validazione in tre livelli
1. estensione (MP3, WAV, M4A, FLAC, OGG) → `unsupported_format` (415) prima di leggere il corpo;
2. ffprobe: contenuto davvero audio e del formato dichiarato, presenza di una traccia audio,
   durata tra 3 s e 60 min → `invalid_audio`, `no_audio_track`, `audio_too_short`,
   `audio_too_long` (422);
3. durante la conversione: picco sotto -60 dBFS → `audio_silent` ("audio senza tracce
   sufficienti").

### Audio normalizzato
Ogni brano ottiene `data/audio/<id>/audio.flac`: FLAC 44,1 kHz, stereo, 16 bit. È il
formato d'ingresso comune per analisi e separazione (BS-RoFormer e htdemucs lavorano a
44,1 kHz) e il player lo riproduce in WebView2. L'originale resta accanto
(`original.<ext>`). Il picco si misura nello stesso passaggio di ffmpeg (`volumedetect`),
senza una seconda decodifica. ffmpeg scrive su un file `.part` rinominato alla fine, e
viene terminato subito in caso di annullamento.

### Cache e duplicati
- File: SHA-256 dell'originale, già calcolato durante l'upload. Se esiste un brano con lo
  stesso checksum, l'anteprima lo segnala e la conferma risponde `duplicate_song` (409) con
  l'id del brano esistente.
- YouTube: prima per URL canonico (`watch?v=<id>`), poi per checksum dopo il download.

### Stato del brano legato al job
Quando un job termina con `failed` o `cancelled` (anche se recuperato dopo un crash del
worker o annullato mentre era in coda), la coda aggiorna nello stesso UPDATE lo stato del
brano collegato. Aggiunto lo stato `cancelled` per i brani; non serve una migrazione perché
gli enum sono stringhe senza vincolo. L'errore mostrato all'utente viene dall'ultimo job.

### Eliminazione di un brano in elaborazione
`DELETE /api/songs/{id}` annulla i job in coda; se uno è in esecuzione chiede l'annullamento
e risponde `song_busy` (409) invece di cancellare file che il worker sta ancora scrivendo.

### YouTube
- yt-dlp come extra opzionale `youtube` con `yt-dlp[default,deno]`: dalla fine del 2025
  yt-dlp richiede un runtime JavaScript esterno per YouTube, e l'extra `deno` lo installa
  come pacchetto Python. L'adapter aggiunge la cartella dell'interprete al `PATH` così che
  yt-dlp lo trovi anche quando l'app parte con `pythonw.exe` senza venv attivo.
  **Da verificare sul PC di test**, insieme al possibile blocco dell'antivirus su `deno.exe`.
- Niente cookie e niente account: nessun aggiramento di limiti d'età, DRM o restrizioni.
- Gli errori di yt-dlp sono tradotti in codici (`video_private`, `video_age_restricted`,
  `video_geo_blocked`, `video_unavailable`, `network_error`, ...). Se un annullamento viene
  trasformato da yt-dlp in un errore generico, il job controlla subito il flag e termina come
  `cancelled`.
- Nessuna miniatura del video: caricarla dall'interfaccia sarebbe una chiamata esterna in
  più.

### Modifica di titolo, artista e album
`PATCH /api/songs/{id}` senza cronologia di annulla/ripristina: il piano la richiede per
accordi, testi, sezioni e grid, che arrivano con l'editor. Se servirà anche per i metadati
si estende `edit_history`.

### Moduli aggiunti all'architettura
`app/importing/` (upload, catalogo, job di import, validazione) e `app/media/` (ffprobe e
ffmpeg), oltre a `app/errors.py` con `AppError`: errore previsto con codice stabile,
tradotto in risposta API con lo stato HTTP giusto (tabella in `app/api/errors.py`) oppure
in errore del job.

## Fase 1 — scheletro (24/11/2026)

### Venv creato con `python -m venv`, non con `uv venv`
Su un PC di sviluppo con Bitdefender Endpoint Security il `python.exe` che uv genera nel venv
(un launcher non firmato) veniva bloccato con "Accesso negato", mentre il launcher standard di
CPython (`Lib\venv\scripts\nt\python.exe`) parte regolarmente. `setup.ps1` quindi:
1. installa Python (ora 3.12) con uv in `.uv\python`;
2. crea `.venv` con `python -m venv --without-pip` usando quell'interprete;
3. lascia a `uv sync` solo l'installazione delle dipendenze (uv riusa il venv esistente).

Per lo stesso motivo **non si usano gli eseguibili degli entry point** in `.venv\Scripts`
(anch'essi launcher di uv): si lancia sempre `python -m ...` (`python -m pytest`,
`python -m app`, `python -m app.worker`). Se il venv esistente non si avvia, `setup.ps1` lo
ricrea.

### SQLite: `BEGIN IMMEDIATE` per le scritture
API e worker sono processi diversi sullo stesso file in modalità WAL. Una transazione `BEGIN`
(deferred) che prima legge e poi scrive fallisce subito con "database is locked" se un altro
processo ha scritto nel frattempo: `busy_timeout` non interviene in quel caso. Il test di
concorrenza l'ha riprodotto. Soluzione: `Database.session()` apre con `BEGIN IMMEDIATE` (prende
subito il lock di scrittura e, se occupato, attende fino a `busy_timeout`);
`Database.read_session()` resta deferred per le letture, che così non bloccano nessuno.

### Coda dei job
- Il claim è un `UPDATE ... WHERE id = ? AND status = 'queued'` (compare-and-set): due worker
  non possono prendere lo stesso job.
- Lo stato iniziale del job dipende dal tipo (es. `separating`, `analyzing`): ogni gestore lo
  dichiara alla registrazione. Non esiste uno stato generico `running`, per restare aderenti
  agli stati del brief.
- Checkpoint per fase in `jobs.checkpoint` (`{"completed": [...], "data": {...}}`): le fasi
  già completate non si rieseguono.
- Chiusura ordinata (stdin chiuso dalla finestra, Ctrl+C): il job torna in coda senza
  consumare un tentativo. Crash del worker: rilevato tramite heartbeat scaduto **o** PID non
  più esistente sullo stesso PC; il job torna in coda e consuma un tentativo (massimo 3, poi
  `failed` con codice `worker_crashed`).
- Annullamento cooperativo: il gestore chiama `ctx.check()` nei cicli lunghi. Le fasi pesanti
  che non possono controllare il flag (es. inferenza in una sola chiamata) andranno eseguite
  in un sottoprocesso terminabile; da decidere nella fase 4.

### Desktop
- API in un thread (uvicorn) e worker in un processo separato, avviati da `app/desktop.py`.
  Il worker osserva il proprio stdin: se la finestra si chiude o va in crash, la pipe si
  chiude e il worker si ferma da solo, senza restare orfano.
- Istanza singola tramite lock su `data/instance.lock`: un secondo avvio apre solo un'altra
  finestra sull'istanza già attiva, senza avviare un secondo worker.
- Porta preferita 8765; se occupata se ne sceglie una libera.
- `pywebview` con `private_mode=False` e `storage_path=data/webview`, così che lo storage del
  browser (preferenze locali dell'interfaccia) sopravviva ai riavvii.
- `python -m app --smoke-test` apre la finestra, verifica che React si sia montato
  (`[data-app-ready]`) e chiude: usato come test automatico della shell desktop.

### Modello dati
- Entità modificabili con colonne `original_*` più correnti, `origin` (`analysis`/`user`) ed
  eliminazione logica (`is_deleted`), così "Ripristina originale" funziona anche su elementi
  cancellati o divisi.
- `edit_history` con `before`/`after` JSON, `group_id` per le operazioni composte (es.
  dividere un accordo) e `undone` per lo stack di ripristino.
- Enum salvati come stringhe senza vincolo CHECK: aggiungere un valore non richiede migrazioni.
- Datetime sempre in UTC con fuso orario (tipo `UTCDateTime`); un datetime senza fuso viene
  rifiutato.
- Le migrazioni non importano tipi dell'app: `env.py` li traduce in tipi SQLAlchemy standard.
  Le migrazioni girano con `foreign_keys=OFF` perché in modalità batch SQLite ricrea le tabelle.

### FFmpeg
Copia portabile da gyan.dev ("release essentials") in `tools\ffmpeg`, scaricata da
`setup.ps1` con verifica SHA-256. Ordine di ricerca: `LOCALCHORDS_FFMPEG_PATH`, poi
`tools\ffmpeg\bin`, poi il PATH. Scelta perché il piano chiede tutto dentro la cartella
dell'app e senza installazioni di sistema.

### Frontend
- Font di sistema (Segoe UI Variable, Cascadia Mono): nessun font scaricato da CDN, l'app deve
  funzionare offline.
- Alias `@/` già configurato per l'aggiunta di shadcn/ui nella fase 8.
- `httpx2` al posto di `httpx` per il `TestClient`: Starlette 1.x segnala `httpx` come
  deprecato.

## Test senza GPU (24/11/2026)

### Audio sintetico al posto di brani reali
Il repository non contiene canzoni: `tests/synth.py` genera al volo una progressione con
accordi, basso, cassa e charleston noti (risultato atteso conosciuto) e una voce con la sintesi
vocale di Windows per Whisper. I test con i modelli veri sono marcati `slow` e tengono i modelli
in `tests/.slowdata` (ignorata da git) per non riscaricarli.

### Correzioni nate dai test
- **Beat sul contrattempo**: il beat tracker di librosa si agganciava al charleston in levare
  (downbeat sbagliati di mezzo battito). `beats._fix_offbeat` confronta l'energia nella banda
  bassa sui beat e a metà tra un beat e l'altro e, se il levare è nettamente più forte (×1,3),
  sposta la griglia di mezzo battito.
- **FFmpeg nella separazione**: audio-separator cerca `ffmpeg` nel PATH e falliva con
  `WinError 2`. Il processo figlio riceve ora `tools\ffmpeg\bin` in testa al PATH.
- **Decodifica per Whisper**: il decoder di faster-whisper (PyAV) usa un'opzione rimossa
  (`metadata_errors`). Il runner decodifica l'audio da solo (soundfile + librosa, mono 16 kHz).
- **Catalogo senza `audio_url`**: l'elenco dei brani non indicava l'audio e il player non si
  attivava aprendo un brano dal catalogo. Ora una sola query segna i brani con audio.

### Playwright con Edge di sistema
I test end-to-end usano `channel: "msedge"`, già presente in Windows (lo stesso motore di
WebView2 usato dall'app): nessun browser da scaricare.

## Modelli di separazione: catalogo, setup e scelta automatica (01/12/2026)

### Solo i modelli a 6 stem
Nel catalogo di audio-separator 0.48.0 (verificato nel `.venv`: `models.json`,
`models-scores.json`, `model-checksums.json` e l'elenco Demucs v4 che la libreria scarica da
`download_checks.json`) producono i 6 stem del mixer solo **htdemucs_6s** (55,0 MB, MIT) e
**BS-Roformer-SW** (699,4 MB, `num_stems: 6` nello yaml; licenza CC-BY-NC-SA-4.0 indicata
dall'autore, non dalla libreria). Le dimensioni vengono dalle risposte HTTP dei file reali.
I Demucs a 4 stem (htdemucs 84 MB, htdemucs_ft 4×84 MB, hdemucs_mmi 167 MB) **non sono
inclusi**: servirebbe un ibrido (4 stem da un modello, chitarra e piano da htdemucs_6s,
«altro» come residuo) con due passaggi e un residuo da ricostruire. Su GPU BS-RoFormer è
migliore su tutto, e su CPU htdemucs_ft costa circa 4 volte il tempo per circa +1 dB SDR su
3 stem soltanto. Gli altri Roformer/MDX/VR del catalogo separano solo voce e strumentale o
fanno de-reverb e DrumSep. Approvato dall'utente.

### Campi del catalogo
`ModelSpec` ha ora `quality_rank`, `stems`, `devices`, `min_vram_mb`, `min_ram_gb`,
`auto_on_cpu`, `tradeoffs`. Le soglie sono **stime prudenti, non misure**: 8 GB di VRAM per
BS-RoFormer SW (la soglia storica del profilo Massima qualità), 2 GB per htdemucs_6s, 8 GB di
RAM per BS-RoFormer su CPU. Vanno confermate sulla RTX 3080 Ti. `model_for_profile()` resta
per compatibilità.

### Installazione dal setup, non durante l'uso
`setup.ps1 -Models auto|all|none` (predefinito `auto`) chiama
`python -m app.separation.install`. Il download usa audio-separator, che **verifica già ogni
file con lo SHA-256** di `model-checksums.json` (contiene tutti i file dei due modelli) e
scrive su `.partial` prima di rinominare. Dopo il download il controllo viene ripetuto. Così
non copiamo hash a mano in PowerShell e i checksum seguono la versione della libreria.
`auto` installa htdemucs_6s e, se PyTorch vede CUDA con almeno 8 GB, anche BS-RoFormer SW.
Un errore di download non interrompe il setup: lo segnala e si può rieseguire.
`download_checks.json` (28 KB) ora fa parte dell'installazione: audio-separator lo legge a
ogni caricamento del modello e, se manca, va in rete. Un modello senza quel file risulta
quindi «non installato». Il download su richiesta resta solo come azione esplicita
(Impostazioni, oppure il pulsante «Scarica e separa» con la dimensione).

### Scelta automatica
In `app/separation/selection.py`: funzioni pure su `Facts` (VRAM, PyTorch CUDA, RAM, modelli
installati), testate con hardware simulato. I modelli si scorrono per `quality_rank`. Ognuno
deve essere installato e utilizzabile: su GPU servono CUDA e VRAM sufficiente; su CPU vale
solo se `auto_on_cpu` (BS-RoFormer su CPU è circa 6 volte la durata del brano: solo
manuale) e con RAM sufficiente. Se nessun modello utilizzabile è installato si propone il
migliore da scaricare, con conferma. Motivo e modelli scartati vanno nel log
(`scelta automatica del modello di separazione`) e nella risposta del separation-plan.
**Cambio di comportamento:** con profilo automatico e dispositivo «Solo CPU» su un PC con
GPU prima veniva usato BS-RoFormer sulla CPU (lentissimo), ora si usa htdemucs_6s.

### Preferenze e compatibilità
Nuova preferenza `separation_model` (`auto` o un id) nella stessa tabella chiave/valore,
senza migrazione: se manca vale `auto`, e un id salvato che non esiste più torna `auto`.
Nuova variabile `LOCALCHORDS_SEPARATION_MODEL` come valore iniziale, come per
`LOCALCHORDS_DEVICE`. Una scelta manuale prevale sul profilo. Con il modello automatico, un
profilo salvato (Leggero o Massima qualità) limita la scelta ai suoi modelli; se il profilo
non è utilizzabile sul PC si sceglie tra tutti e lo si dice nella nota.

### Fallback ed errori
Solo con la scelta automatica, e al massimo 2 volte. Se una separazione fallisce con
`vram_insufficient`, `out_of_memory` o `model_corrupt`, si esclude la coppia
(modello, dispositivo) e si ripete la scelta. Per un modello escluso su GPU si prova la sua
versione su CPU, se ammessa. Il fallback non scarica mai: se il modello successivo non è
installato si mostra l'errore originale. Una scelta manuale non viene cambiata in silenzio.
Il processo figlio classifica gli errori (`_classify` in `runner.py`): «CUDA out of memory»
diventa `vram_insufficient`, un mismatch SHA-256 diventa `model_corrupt`. Prima di separare,
`corrupted_files()` confronta i pesi con gli SHA-256 pubblicati. Il risultato è in cache per
percorso, dimensione e data di modifica: i circa 700 MB si leggono una sola volta per
processo worker. Senza questo controllo audio-separator, trovando un file danneggiato, lo
cancellerebbe e lo riscaricherebbe da solo.

## Dimensione della finestra del testo (01/12/2026)

### Quale finestra
La «finestra del testo» è il karaoke di `LyricsPanel` (testo con gli accordi sopra le parole,
scorrimento automatico, clic per saltare). `ChordSheet` è la griglia delle battute, senza
parole, e non è stata toccata.

### Due controlli separati
Font e altezza sono separati perché rispondono a esigenze diverse: leggere da lontano
(font) e vedere più o meno righe senza scorrere la pagina (altezza). Un solo «zoom» avrebbe
costretto a ingrandire anche la finestra per leggere meglio. Il font è applicato
all'elenco; parole e accordi usano `em` (accordi a 0,75 em, riga a 4/3). Così a 16 px
l'aspetto è identico a prima: `text-base` per le parole, `text-xs` per gli accordi su una
riga di 16 px, `max-h-[28rem]` = 448 px.

### Limiti
Font 12-32 px: sotto i 12 px gli accordi scendono a 9 px e non si leggono; a 32 px una
parola lunga sta ancora nella colonna centrale con la finestra minima di 1280 px. Altezza
192-1200 px (resta `max-height`, come prima): almeno 3-4 righe visibili al minimo, e oltre i
1200 px la finestra supera lo schermo e la pagina scorre comunque. Gli stessi limiti sono
validati dal backend (`DisplayPreferences`) e dal frontend (`lib/lyricsLayout.ts`, con test
Vitest).

### Persistenza
Due nuove chiavi nelle preferenze di visualizzazione esistenti (`display.lyrics_font_px`,
`display.lyrics_height_px`), senza migrazione: se mancano valgono i predefiniti. Il `PUT
/settings/display` sostituisce tutti i campi, quindi `SongWorkspace` tiene l'ultima versione
completa e la invia sempre per intero: cambiare la notazione non azzera più la dimensione del
testo, e viceversa. Il salvataggio parte 400 ms dopo l'ultimo cambiamento, così trascinare la
maniglia non genera una richiesta a ogni pixel. Se un valore salvato è fuori dai limiti, si
scarta solo quello e le altre preferenze restano.

### Accessibilità
Il font si regola con un `input range` nativo, che si usa da tastiera con frecce e
Home/Fine e ha `aria-valuetext` in pixel, più i pulsanti A−/A+. L'altezza segue il pattern
ARIA «window splitter»: `role="separator"` focalizzabile con `aria-valuenow`, min e max,
frecce, PagSu/PagGiù e Home/Fine.
