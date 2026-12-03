(() => {
  const locales = {
    en: {
      meta: {
        title: "Transcript | Archi-IT Labs",
        description:
          "Transcript turns audio and video into clear transcripts, summaries, and exports for Archi-IT Labs.",
      },
      nav: {
        why: "Why",
        screenshots: "Screenshots",
        workflow: "Workflow",
        suite: "Suite",
        faq: "FAQ",
      },
      actions: {
        github: "Open GitHub",
        screenshots: "See screenshots",
        kofi: "Support on Ko-fi",
        archiIt: "Visit Archi-IT",
        wallcraft: "Open WallCraft",
        snapslate: "Open SnapSlate",
        visit: "Visit",
        open: "Open",
        support: "Support",
      },
      lang: { label: "Language" },
      hero: {
        title: "Audio in. Clear transcript out.",
        lead:
          "Transcript turns local audio and video files into clean transcripts, summaries, and exports you can use right away.",
        note:
          "Local processing keeps your files on your machine and your outputs ready when the run finishes.",
        badge: "Real app screenshot",
        preview1: "Processing view",
        preview2: "Result view",
        chips: [
          "Local-first",
          "Whisper / Faster-Whisper",
          "Optional diarization",
          "TXT, MD, Report, SRT, JSON",
        ],
      },
      why: {
        eyebrow: "Why",
        title: "Keep the work useful, not the noise.",
        lead:
          "Transcript stays focused on the part that matters: turn spoken material into something you can read, send, archive, and reuse.",
        items: [
          {
            title: "Read faster",
            text: "Short copy, clear hierarchy, and the useful answer first.",
          },
          {
            title: "Keep the structure",
            text: "A transcript stays usable as a summary, report, or archived reference.",
          },
          {
            title: "Work locally",
            text: "The app stays on your machine and uses local engines when they are available.",
          },
        ],
      },
      screenshots: {
        eyebrow: "Screenshots",
        title: "Workspace in action.",
        lead:
          "Setup, processing, and export are shown at a glance.",
        cards: [
          {
            title: "Ready",
            text: "Settings, file queue, and log before launch.",
          },
          {
            title: "Processing",
            text: "Live status, progress, and engine feedback during the run.",
          },
          {
            title: "Done",
            text: "Outputs, logs, and open-folder actions when the export is ready.",
          },
        ],
      },
      workflow: {
        eyebrow: "Workflow",
        title: "A short path from audio to output.",
        lead:
          "The app keeps the path simple: add media, choose the setup, process locally, and export the result.",
        steps: [
          {
            title: "Add media",
            text: "Drop in audio or video files from a meeting, interview, or session.",
          },
          {
            title: "Choose the setup",
            text: "Pick the language, engine, preset, audio treatment, and optional speaker separation.",
          },
          {
            title: "Process locally",
            text: "Transcript prepares the audio, runs the model, and keeps the work on your machine.",
          },
          {
            title: "Export and open",
            text: "Open the transcript or the folder as soon as the export is ready.",
          },
        ],
      },
      suite: {
        eyebrow: "Suite",
        title: "Part of the Archi-IT Labs suite.",
        lead:
          "Transcript follows the same clear visual language as the rest of the tools and links directly to the Archi-IT hub.",
        cards: [
          {
            title: "Archi-IT.fr",
            text: "Main hub for products, services, and references.",
            link: "Visit Archi-IT",
          },
          {
            title: "WallCraft Pro",
            text: "Wallpaper composition for uneven multi-monitor desks.",
            link: "Open WallCraft",
          },
          {
            title: "SnapSlate",
            text: "Capture and export Windows procedures without losing structure.",
            link: "Open SnapSlate",
          },
          {
            title: "Ko-fi",
            text: "Support the work if Transcript saves you time.",
            link: "Support on Ko-fi",
          },
        ],
      },
      faq: {
        eyebrow: "FAQ",
        title: "Short answers before you start.",
        lead: "A few direct answers for the most common questions.",
        items: [
          {
            q: "Does Transcript need the cloud?",
            a: "No. It is local-first and uses local engines when they are available.",
          },
          {
            q: "Which files are supported?",
            a: "Audio and video files such as MP3, WAV, M4A, MP4, MKV, FLAC, and WEBM.",
          },
          {
            q: "What can it export?",
            a: "Structured TXT, raw TXT, Markdown, report, SRT, and JSON.",
          },
          {
            q: "Does Transcript separate speakers?",
            a: "Yes. When diarization is enabled, Transcript can split voices and keep the transcript easier to read.",
          },
          {
            q: "Is Transcript part of Archi-IT Labs?",
            a: "Yes. It follows the same sober design language as WallCraft Pro and SnapSlate.",
          },
        ],
      },
      cta: {
        eyebrow: "Ready",
        title: "Ready to fit into your workflow?",
        lead:
          "Open the source, check the suite, and support the project if it saves you time.",
        primary: "Open GitHub",
        secondary: "Visit Archi-IT",
        tertiary: "Support on Ko-fi",
      },
      footer: {
        lead:
          "Transcript is a local transcription tool from Archi-IT Labs. Clear output, compact interface, and the same calm presentation as the rest of the suite.",
      },
    },
    fr: {
      meta: {
        title: "Transcript | Archi-IT Labs",
        description:
          "Transcript transforme l'audio et la vidéo en transcriptions claires, synthèses et exports pour Archi-IT Labs.",
      },
      nav: {
        why: "Pourquoi",
        screenshots: "Captures",
        workflow: "Workflow",
        suite: "Suite",
        faq: "FAQ",
      },
      actions: {
        github: "Ouvrir GitHub",
        screenshots: "Voir les captures",
        kofi: "Soutenir sur Ko-fi",
        archiIt: "Visiter Archi-IT",
        wallcraft: "Ouvrir WallCraft",
        snapslate: "Ouvrir SnapSlate",
        visit: "Visiter",
        open: "Ouvrir",
        support: "Soutenir",
      },
      lang: { label: "Langue" },
      hero: {
        title: "De l'audio. Une transcription claire.",
        lead:
          "Transcript transforme des fichiers audio et vidéo locaux en transcriptions propres, synthèses et exports utilisables tout de suite.",
        note:
          "Le traitement local garde vos fichiers sur la machine et vos sorties prêtes dès la fin du traitement.",
        badge: "Capture réelle de l'application",
        preview1: "Vue du traitement",
        preview2: "Vue du résultat",
        chips: [
          "Local d'abord",
          "Whisper / Faster-Whisper",
          "Diarisation optionnelle",
          "TXT, MD, Compte rendu, SRT, JSON",
        ],
      },
      why: {
        eyebrow: "Pourquoi",
        title: "Garder l'essentiel, pas le bruit.",
        lead:
          "Transcript reste concentré sur ce qui compte: transformer la parole en contenu lisible, partageable, archivable et réutilisable.",
        items: [
          {
            title: "Lire plus vite",
            text: "Un texte court, une hierarchie claire et la reponse utile en premier.",
          },
          {
            title: "Garder la structure",
            text: "La transcription reste exploitable en synthese, compte rendu ou reference archivee.",
          },
          {
            title: "Travailler en local",
            text: "L'application reste sur la machine et utilise les moteurs locaux quand ils sont disponibles.",
          },
        ],
      },
      screenshots: {
        eyebrow: "Captures",
        title: "L'espace de travail en action.",
        lead:
          "La préparation, le traitement et l'export sont visibles d'un coup d'œil.",
        cards: [
          {
            title: "Pret",
            text: "Réglages, liste de fichiers et journal avant lancement.",
          },
          {
            title: "Traitement",
            text: "Statut live, progression et retour du moteur pendant l'execution.",
          },
          {
            title: "Termine",
            text: "Sorties, journal et actions d'ouverture quand l'export est prêt.",
          },
        ],
      },
      workflow: {
        eyebrow: "Workflow",
        title: "Un chemin court de l'audio a la sortie.",
        lead:
          "L'application reste simple: ajouter le media, choisir le mode, traiter en local et exporter le resultat.",
        steps: [
          {
            title: "Ajouter les fichiers",
            text: "Deposer des fichiers audio ou video provenant d'une reunion, d'un entretien ou d'une session.",
          },
          {
            title: "Choisir le mode",
            text: "Selectionner la langue, le moteur, le preset, le traitement audio et la separation des voix si besoin.",
          },
          {
            title: "Traiter en local",
            text: "Transcript prepare l'audio, lance le modele et garde le travail sur la machine.",
          },
          {
            title: "Exporter et ouvrir",
            text: "Ouvrir la transcription ou le dossier des que l'export est pret.",
          },
        ],
      },
      suite: {
        eyebrow: "Suite",
        title: "Fait partie de la suite Archi-IT Labs.",
        lead:
          "Transcript suit la même ligne visuelle que les autres outils et renvoie directement vers le hub Archi-IT.",
        cards: [
          {
            title: "Archi-IT.fr",
            text: "Hub principal pour les produits, services et references.",
            link: "Visiter Archi-IT",
          },
          {
            title: "WallCraft Pro",
            text: "Composition de fonds d'ecran pour bureaux multi-ecrans irreguliers.",
            link: "Ouvrir WallCraft",
          },
          {
            title: "SnapSlate",
            text: "Capturer et exporter des procedures Windows sans perdre la structure.",
            link: "Ouvrir SnapSlate",
          },
          {
            title: "Ko-fi",
            text: "Soutenir le travail si Transcript vous fait gagner du temps.",
            link: "Soutenir sur Ko-fi",
          },
        ],
      },
      faq: {
        eyebrow: "FAQ",
        title: "Reponses rapides avant de commencer.",
        lead: "Quelques reponses directes aux questions les plus courantes.",
        items: [
          {
            q: "Transcript a-t-il besoin du cloud ?",
            a: "Non. Il privilegie le local et utilise des moteurs locaux quand ils sont disponibles.",
          },
          {
            q: "Quels fichiers sont pris en charge ?",
            a: "Des fichiers audio et video comme MP3, WAV, M4A, MP4, MKV, FLAC et WEBM.",
          },
          {
            q: "Que peut-il exporter ?",
            a: "TXT structure, TXT brut, Markdown, compte rendu, SRT et JSON.",
          },
          {
            q: "Transcript sépare-t-il les voix ?",
            a: "Oui. Quand la diarisation est activée, Transcript peut séparer les voix et rendre la transcription plus lisible.",
          },
          {
            q: "Transcript fait-il partie d'Archi-IT Labs ?",
            a: "Oui. Il suit la meme ligne sobre que WallCraft Pro et SnapSlate.",
          },
        ],
      },
      cta: {
        eyebrow: "Pret",
        title: "Pret a entrer dans votre flux de travail ?",
        lead:
          "Ouvrez le code, regardez la suite et soutenez le projet s'il vous fait gagner du temps.",
        primary: "Ouvrir GitHub",
        secondary: "Visiter Archi-IT",
        tertiary: "Soutenir sur Ko-fi",
      },
      footer: {
        lead:
          "Transcript est un outil local de transcription d'Archi-IT Labs. Une sortie claire, une interface compacte et la même présentation calme que le reste de la suite.",
      },
    },
    es: {
      meta: {
        title: "Transcript | Archi-IT Labs",
        description:
          "Transcript convierte audio y video en transcripciones claras, resúmenes y exportaciones para Archi-IT Labs.",
      },
      nav: {
        why: "Por qué",
        screenshots: "Capturas",
        workflow: "Flujo",
        suite: "Suite",
        faq: "FAQ",
      },
      actions: {
        github: "Abrir GitHub",
        screenshots: "Ver capturas",
        kofi: "Apoyar en Ko-fi",
        archiIt: "Visitar Archi-IT",
        wallcraft: "Abrir WallCraft",
        snapslate: "Abrir SnapSlate",
        visit: "Visitar",
        open: "Abrir",
        support: "Apoyar",
      },
      lang: { label: "Idioma" },
      hero: {
        title: "Audio dentro. Transcripcion clara fuera.",
        lead:
          "Transcript convierte archivos de audio y video locales en transcripciones limpias, resúmenes y exportaciones que puedes usar enseguida.",
        note:
          "El procesamiento local mantiene tus archivos en tu equipo y deja las salidas listas al terminar.",
        badge: "Captura real de la aplicacion",
        preview1: "Vista de procesamiento",
        preview2: "Vista de resultado",
        chips: [
          "Prioridad local",
          "Whisper / Faster-Whisper",
          "Diarizacion opcional",
          "TXT, MD, Informe, SRT, JSON",
        ],
      },
      why: {
        eyebrow: "Por qué",
        title: "Mantener lo util, no el ruido.",
        lead:
          "Transcript se centra en lo que importa: convertir la palabra en contenido legible, compartible, archivable y reutilizable.",
        items: [
          {
            title: "Leer mas rapido",
            text: "Texto corto, jerarquia clara y la respuesta util primero.",
          },
          {
            title: "Mantener la estructura",
            text: "La transcripcion sigue siendo util como resumen, informe o referencia archivada.",
          },
          {
            title: "Trabajar en local",
            text: "La aplicacion se queda en tu equipo y usa motores locales cuando estan disponibles.",
          },
        ],
      },
      screenshots: {
        eyebrow: "Capturas",
        title: "El espacio de trabajo en accion.",
        lead:
          "Configuracion, procesamiento y exportacion visibles de un vistazo.",
        cards: [
          {
            title: "Listo",
            text: "Ajustes, cola de archivos y registro antes de iniciar.",
          },
          {
            title: "Procesando",
            text: "Estado en vivo, progreso y respuesta del motor durante la ejecucion.",
          },
          {
            title: "Terminado",
            text: "Salidas, registro y acciones para abrir carpetas cuando el export esta listo.",
          },
        ],
      },
      workflow: {
        eyebrow: "Flujo",
        title: "Un camino corto del audio a la salida.",
        lead:
          "La app mantiene el proceso simple: agregar medios, elegir la configuracion, procesar en local y exportar el resultado.",
        steps: [
          {
            title: "Agregar archivos",
            text: "Soltar archivos de audio o video de una reunion, entrevista o sesion.",
          },
          {
            title: "Elegir la configuracion",
            text: "Seleccionar idioma, motor, preset, tratamiento de audio y separacion de voces si hace falta.",
          },
          {
            title: "Procesar en local",
            text: "Transcript prepara el audio, ejecuta el modelo y mantiene el trabajo en tu equipo.",
          },
          {
            title: "Exportar y abrir",
            text: "Abrir la transcripcion o la carpeta en cuanto el export esta listo.",
          },
        ],
      },
      suite: {
        eyebrow: "Suite",
        title: "Parte de la suite Archi-IT Labs.",
        lead:
          "Transcript sigue el mismo lenguaje visual que el resto de las herramientas y enlaza directamente con el hub Archi-IT.",
        cards: [
          {
            title: "Archi-IT.fr",
            text: "Hub principal de productos, servicios y referencias.",
            link: "Visitar Archi-IT",
          },
          {
            title: "WallCraft Pro",
            text: "Composicion de fondos para escritorios multi-monitor irregulares.",
            link: "Abrir WallCraft",
          },
          {
            title: "SnapSlate",
            text: "Capturar y exportar procedimientos de Windows sin perder la estructura.",
            link: "Abrir SnapSlate",
          },
          {
            title: "Ko-fi",
            text: "Apoyar el trabajo si Transcript te ahorra tiempo.",
            link: "Apoyar en Ko-fi",
          },
        ],
      },
      faq: {
        eyebrow: "FAQ",
        title: "Respuestas cortas antes de empezar.",
        lead: "Algunas respuestas directas para las preguntas mas comunes.",
        items: [
          {
            q: "¿Transcript necesita la nube?",
            a: "No. Da prioridad al trabajo local y usa motores locales cuando estan disponibles.",
          },
          {
            q: "¿Qué archivos admite?",
            a: "Archivos de audio y video como MP3, WAV, M4A, MP4, MKV, FLAC y WEBM.",
          },
          {
            q: "¿Qué puede exportar?",
            a: "TXT estructurado, TXT bruto, Markdown, informe, SRT y JSON.",
          },
          {
            q: "¿Transcript separa las voces?",
            a: "Si. Cuando la diarizacion esta activada, Transcript puede separar las voces y hacer la transcripcion mas legible.",
          },
          {
            q: "¿Transcript forma parte de Archi-IT Labs?",
            a: "Si. Sigue la misma linea sobria que WallCraft Pro y SnapSlate.",
          },
        ],
      },
      cta: {
        eyebrow: "Listo",
        title: "Listo para entrar en tu flujo de trabajo?",
        lead:
          "Abre el codigo, revisa la suite y apoya el proyecto si te ahorra tiempo.",
        primary: "Abrir GitHub",
        secondary: "Visitar Archi-IT",
        tertiary: "Apoyar en Ko-fi",
      },
      footer: {
        lead:
          "Transcript es una herramienta local de transcripcion de Archi-IT Labs. Salida clara, interfaz compacta y la misma presentacion tranquila que el resto de la suite.",
      },
    },
    de: {
      meta: {
        title: "Transcript | Archi-IT Labs",
        description:
          "Transcript macht aus Audio und Video klare Transkripte, Zusammenfassungen und Exporte fuer Archi-IT Labs.",
      },
      nav: {
        why: "Warum",
        screenshots: "Screenshots",
        workflow: "Ablauf",
        suite: "Suite",
        faq: "FAQ",
      },
      actions: {
        github: "GitHub oeffnen",
        screenshots: "Screenshots ansehen",
        kofi: "Auf Ko-fi unterstuetzen",
        archiIt: "Archi-IT besuchen",
        wallcraft: "WallCraft oeffnen",
        snapslate: "SnapSlate oeffnen",
        visit: "Besuchen",
        open: "Oeffnen",
        support: "Unterstuetzen",
      },
      lang: { label: "Sprache" },
      hero: {
        title: "Audio rein. Klare Transkription raus.",
        lead:
          "Transcript verwandelt lokale Audio- und Videodateien in saubere Transkripte, Zusammenfassungen und Exporte, die sofort nutzbar sind.",
        note:
          "Lokale Verarbeitung laesst deine Dateien auf dem Rechner und die Ausgaben direkt nach Abschluss bereit.",
        badge: "Echter App-Screenshot",
        preview1: "Verarbeitung",
        preview2: "Ergebnis",
        chips: [
          "Local first",
          "Whisper / Faster-Whisper",
          "Optionale Sprechertrennung",
          "TXT, MD, Bericht, SRT, JSON",
        ],
      },
      why: {
        eyebrow: "Warum",
        title: "Weniger Laerm, mehr Nutzen.",
        lead:
          "Transcript konzentriert sich auf das Wesentliche: Gesprochenes in lesbaren, teilbaren, archivierbaren und wiederverwendbaren Inhalt verwandeln.",
        items: [
          {
            title: "Schneller lesen",
            text: "Kurzer Text, klare Struktur und die wichtigste Antwort zuerst.",
          },
          {
            title: "Struktur behalten",
            text: "Das Transkript bleibt als Zusammenfassung, Bericht oder Archivreferenz nutzbar.",
          },
          {
            title: "Lokal arbeiten",
            text: "Die App bleibt auf deinem Rechner und nutzt lokale Engines, wenn sie verfuegbar sind.",
          },
        ],
      },
      screenshots: {
        eyebrow: "Screenshots",
        title: "Der Arbeitsbereich in Aktion.",
        lead:
          "Einrichtung, Verarbeitung und Export auf einen Blick.",
        cards: [
          {
            title: "Bereit",
            text: "Einstellungen, Dateiliste und Protokoll vor dem Start.",
          },
          {
            title: "In Arbeit",
            text: "Live-Status, Fortschritt und Rueckmeldung der Engine waehrend des Laufs.",
          },
          {
            title: "Fertig",
            text: "Ausgaben, Protokoll und Ordneraktionen, wenn der Export bereit ist.",
          },
        ],
      },
      workflow: {
        eyebrow: "Ablauf",
        title: "Ein kurzer Weg von Audio zu Output.",
        lead:
          "Die App haelt den Weg einfach: Medien hinzufuegen, Setup waehlen, lokal verarbeiten und das Ergebnis exportieren.",
        steps: [
          {
            title: "Medien hinzufuegen",
            text: "Audio- oder Videodateien aus Meeting, Interview oder Session hinzufuegen.",
          },
          {
            title: "Setup waehlen",
            text: "Sprache, Engine, Preset, Audiobehandlung und optionale Sprechertrennung festlegen.",
          },
          {
            title: "Lokal verarbeiten",
            text: "Transcript bereitet Audio vor, startet das Modell und laesst die Arbeit auf deinem Rechner.",
          },
          {
            title: "Exportieren und oeffnen",
            text: "Transkript oder Ordner oeffnen, sobald der Export bereit ist.",
          },
        ],
      },
      suite: {
        eyebrow: "Suite",
        title: "Teil der Archi-IT Labs Suite.",
        lead:
          "Transcript folgt derselben klaren visuellen Sprache wie die anderen Tools und verweist direkt auf das Archi-IT-Hub.",
        cards: [
          {
            title: "Archi-IT.fr",
            text: "Zentrales Hub fuer Produkte, Services und Referenzen.",
            link: "Archi-IT besuchen",
          },
          {
            title: "WallCraft Pro",
            text: "Wallpaper-Komposition fuer ungleichmaessige Multi-Monitor-Setups.",
            link: "WallCraft oeffnen",
          },
          {
            title: "SnapSlate",
            text: "Windows-Prozesse erfassen und exportieren, ohne die Struktur zu verlieren.",
            link: "SnapSlate oeffnen",
          },
          {
            title: "Ko-fi",
            text: "Unterstuetze die Arbeit, wenn Transcript dir Zeit spart.",
            link: "Auf Ko-fi unterstuetzen",
          },
        ],
      },
      faq: {
        eyebrow: "FAQ",
        title: "Kurze Antworten vor dem Start.",
        lead: "Ein paar direkte Antworten auf die haeufigsten Fragen.",
        items: [
          {
            q: "Benoetigt Transcript die Cloud?",
            a: "Nein. Es arbeitet lokal und nutzt lokale Engines, wenn sie verfuegbar sind.",
          },
          {
            q: "Welche Dateien werden unterstuetzt?",
            a: "Audio- und Videodateien wie MP3, WAV, M4A, MP4, MKV, FLAC und WEBM.",
          },
          {
            q: "Was kann es exportieren?",
            a: "Strukturiertes TXT, rohes TXT, Markdown, Bericht, SRT und JSON.",
          },
          {
            q: "Trennt Transcript Sprecher?",
            a: "Ja. Wenn die Sprechertrennung aktiviert ist, kann Transcript Stimmen trennen und das Transkript lesbarer machen.",
          },
          {
            q: "Ist Transcript Teil von Archi-IT Labs?",
            a: "Ja. Es folgt derselben klaren, sachlichen Linie wie WallCraft Pro und SnapSlate.",
          },
        ],
      },
      cta: {
        eyebrow: "Bereit",
        title: "Bereit fuer deinen Workflow?",
        lead:
          "Oeffne den Quellcode, sieh dir die Suite an und unterstuetze das Projekt, wenn es dir Zeit spart.",
        primary: "GitHub oeffnen",
        secondary: "Archi-IT besuchen",
        tertiary: "Auf Ko-fi unterstuetzen",
      },
      footer: {
        lead:
          "Transcript ist ein lokales Transkriptionswerkzeug von Archi-IT Labs. Klare Ausgabe, kompakte Oberflaeche und dieselbe ruhige Praesentation wie der Rest der Suite.",
      },
    },
  };

  const supportedLocales = Object.keys(locales);
  const fallbackLocale = "en";
  const root = document.documentElement;
  const languageButtons = Array.from(document.querySelectorAll("[data-lang]"));
  const titleNode = document.querySelector("title");
  const metaDescription = document.querySelector('meta[name="description"]');
  const ogTitle = document.querySelector('meta[property="og:title"]');
  const ogDescription = document.querySelector('meta[property="og:description"]');
  const twitterTitle = document.querySelector('meta[name="twitter:title"]');
  const twitterDescription = document.querySelector('meta[name="twitter:description"]');

  function getValue(dict, path) {
    return path.split(".").reduce((value, part) => {
      if (value && typeof value === "object" && part in value) {
        return value[part];
      }
      return undefined;
    }, dict);
  }

  function setMeta(localeDict) {
    const title = getValue(localeDict, "meta.title") || locales.en.meta.title;
    const description =
      getValue(localeDict, "meta.description") || locales.en.meta.description;

    if (titleNode) titleNode.textContent = title;
    if (metaDescription) metaDescription.content = description;
    if (ogTitle) ogTitle.content = title;
    if (ogDescription) ogDescription.content = description;
    if (twitterTitle) twitterTitle.content = title;
    if (twitterDescription) twitterDescription.content = description;
  }

  function setLocaleText(localeDict) {
    document.querySelectorAll("[data-i18n]").forEach((element) => {
      const key = element.dataset.i18n;
      const value = getValue(localeDict, key) ?? getValue(locales.en, key);
      if (value == null) {
        return;
      }

      if (element.tagName === "IMG") {
        element.alt = String(value);
        return;
      }

      element.textContent = String(value);
    });
  }

  function updateLanguageButtons(locale) {
    languageButtons.forEach((button) => {
      const isActive = button.dataset.lang === locale;
      button.classList.toggle("is-active", isActive);
      button.setAttribute("aria-pressed", isActive ? "true" : "false");
    });
  }

  function readStoredLocale() {
    try {
      const stored = localStorage.getItem("transcript-lang");
      return stored && supportedLocales.includes(stored) ? stored : "";
    } catch {
      return "";
    }
  }

  function detectLocale() {
    const stored = readStoredLocale();
    if (stored) {
      return stored;
    }

    const candidates =
      navigator.languages && navigator.languages.length > 0
        ? navigator.languages
        : [navigator.language || ""];

    for (const candidate of candidates) {
      if (!candidate) continue;
      const normalized = candidate.toLowerCase();
      const base = normalized.split("-")[0];
      if (supportedLocales.includes(normalized)) {
        return normalized;
      }
      if (supportedLocales.includes(base)) {
        return base;
      }
    }

    return fallbackLocale;
  }

  function persistLocale(locale) {
    try {
      localStorage.setItem("transcript-lang", locale);
    } catch {
      // Ignore storage errors.
    }
  }

  function applyLocale(locale, persist = false) {
    const chosenLocale = supportedLocales.includes(locale)
      ? locale
      : fallbackLocale;
    const localeDict = locales[chosenLocale] || locales.en;

    root.lang = chosenLocale;
    root.dataset.locale = chosenLocale;
    setLocaleText(localeDict);
    setMeta(localeDict);
    updateLanguageButtons(chosenLocale);

    if (persist) {
      persistLocale(chosenLocale);
    }
  }

  function bindLanguageButtons() {
    languageButtons.forEach((button) => {
      button.addEventListener("click", () => {
        const locale = button.dataset.lang || fallbackLocale;
        applyLocale(locale, true);
      });
    });
  }

  function setupReveal() {
    const observerOptions = {
      threshold: 0.1,
      rootMargin: "0px 0px -50px 0px",
    };

    const observer = new IntersectionObserver((entries) => {
      entries.forEach((entry) => {
        if (entry.isIntersecting) {
          entry.target.classList.add("is-visible");
          observer.unobserve(entry.target);
        }
      });
    }, observerOptions);

    document.querySelectorAll(".reveal").forEach((el) => {
      observer.observe(el);
    });
  }

  function setupMobileNav() {
    const toggle = document.querySelector(".mobile-nav-toggle");
    const nav = document.querySelector(".nav-links");
    if (!toggle || !nav) return;

    toggle.addEventListener("click", () => {
      const isExpanded = toggle.getAttribute("aria-expanded") === "true";
      toggle.setAttribute("aria-expanded", !isExpanded);
      nav.classList.toggle("is-active");
      document.body.style.overflow = isExpanded ? "" : "hidden";
    });

    nav.querySelectorAll("a").forEach((link) => {
      link.addEventListener("click", () => {
        toggle.setAttribute("aria-expanded", "false");
        nav.classList.remove("is-active");
        document.body.style.overflow = "";
      });
    });
  }

  function setupLightbox() {
    const lightbox = document.querySelector(".lightbox");
    const lightboxImg = lightbox?.querySelector(".lightbox-image");
    const closeBtn = lightbox?.querySelector(".lightbox-close");
    if (!lightbox || !lightboxImg || !closeBtn) return;

    document.querySelectorAll(".lightbox-trigger").forEach((trigger) => {
      trigger.addEventListener("click", (e) => {
        e.preventDefault();
        const img = trigger.querySelector("img");
        if (!img) return;

        lightboxImg.src = trigger.href || img.src;
        lightboxImg.alt = img.alt;
        lightbox.classList.add("is-active");
        lightbox.setAttribute("aria-hidden", "false");
        document.body.style.overflow = "hidden";
      });
    });

    const closeLightbox = () => {
      lightbox.classList.remove("is-active");
      lightbox.setAttribute("aria-hidden", "true");
      document.body.style.overflow = "";
    };

    closeBtn.addEventListener("click", closeLightbox);
    lightbox.addEventListener("click", (e) => {
      if (e.target === lightbox) closeLightbox();
    });

    window.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && lightbox.classList.contains("is-active")) {
        closeLightbox();
      }
    });
  }

  function setupFAQ() {
    const questions = document.querySelectorAll(".faq-question");
    questions.forEach((btn) => {
      btn.addEventListener("click", () => {
        const isExpanded = btn.getAttribute("aria-expanded") === "true";
        
        // Optional: close other accordions
        // questions.forEach(other => {
        //   if (other !== btn) other.setAttribute("aria-expanded", "false");
        // });

        btn.setAttribute("aria-expanded", !isExpanded);
      });
    });
  }

  document.addEventListener("DOMContentLoaded", () => {
    bindLanguageButtons();
    applyLocale(detectLocale(), false);
    setupReveal();
    setupMobileNav();
    setupLightbox();
    setupFAQ();
  });
})();
