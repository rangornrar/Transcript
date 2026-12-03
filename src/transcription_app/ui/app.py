"""Interface V10.2 : un parcours lisible pour transcrire, vérifier et corriger."""

from pathlib import Path
from dataclasses import replace
import os
import queue
import time
import math
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

from transcription_app.application.queue import JobQueue
from transcription_app.config.settings import SettingsStore
from transcription_app.domain.models import JobStatus, TranscriptionJob
from transcription_app.domain.segments import collapse_repetition_cascades, merge_speakers
from transcription_app.infrastructure.diarization import LocalSpeakerDiarizer
from transcription_app.infrastructure.persistence import ProjectStore
from transcription_app.infrastructure.transcription import WhisperEngine
from transcription_app.infrastructure.export import export_segments, timestamp
from transcription_app.infrastructure.live import LiveTranscriber
from transcription_app.infrastructure.quality import profile_for


class TranscriptApp(tk.Tk):
    """UI principale. Les traitements lourds sont délégués à JobQueue."""

    COLORS = {
        "background": "#F7F5F1",
        "surface": "#FFFFFF",
        "surface_2": "#F2F5F9",
        "sidebar": "#EAF0FF",
        "border": "#DDE4EE",
        "text": "#24324A",
        "muted": "#6F7C8F",
        "accent": "#5B78F6",
        "accent_hover": "#4966DD",
        "accent_soft": "#E5EBFF",
        "success": "#267B60",
        "success_soft": "#DFF4EB",
        "warning": "#9B691D",
        "warning_soft": "#FFF1D2",
        "danger": "#B94E5D",
        "danger_soft": "#FDE6E8",
        "coral": "#DF6F50",
        "coral_soft": "#FDEBE5",
    }

    def __init__(self) -> None:
        super().__init__()
        self.title("Transcript · V11.0.0")
        self.geometry("1320x820")
        self.minsize(1080, 700)
        self.configure(background=self.COLORS["background"])
        self.settings_store = SettingsStore(Path(".transcript") / "settings.json")
        self.settings = self.settings_store.load()
        self.events: queue.Queue[TranscriptionJob] = queue.Queue()
        self.jobs: dict[str, TranscriptionJob] = {}
        self.active_job_id: str | None = None
        self.live_service: LiveTranscriber | None = None
        self.live_events: queue.Queue[tuple[str, object]] = queue.Queue()
        self._tooltip_window: tk.Toplevel | None = None
        self._tooltip_after_id: str | None = None
        self.project_store = ProjectStore(Path(".transcript") / "projects.db")
        self.queue_service = JobQueue(WhisperEngine(), self.project_store, self.events.put)
        self._configure_style()
        self._build_shell()
        self._build_new_page()
        self._build_live_page()
        self._build_queue_page()
        self._build_results_page()
        self._build_speakers_page()
        self._build_history_page()
        self._build_settings_page()
        self._build_logs_page()
        self._load_history()
        self.after(120, self._drain_events)
        self.after(100, self._drain_live_events)
        self.protocol("WM_DELETE_WINDOW", self._close)

    def _configure_style(self) -> None:
        style = ttk.Style(self)
        style.theme_use("clam")
        c = self.COLORS
        style.configure("TFrame", background=c["background"])
        style.configure("Card.TFrame", background=c["surface"])
        style.configure(
            "CardContainer.TFrame",
            background=c["surface"],
            bordercolor=c["border"],
            borderwidth=1,
            relief="solid",
        )
        style.configure("Sidebar.TFrame", background=c["sidebar"])
        style.configure(
            "TLabel",
            background=c["background"],
            foreground=c["text"],
            font=("Segoe UI Variable Text", 10),
        )
        style.configure("Muted.TLabel", background=c["background"], foreground=c["muted"])
        style.configure("Sidebar.TLabel", background=c["sidebar"], foreground=c["text"])
        style.configure("SidebarMuted.TLabel", background=c["sidebar"], foreground=c["muted"])
        style.configure(
            "Eyebrow.TLabel",
            background=c["background"],
            foreground=c["accent"],
            font=("Segoe UI Variable Text", 9, "bold"),
        )
        style.configure(
            "PageTitle.TLabel",
            background=c["background"],
            foreground=c["text"],
            font=("Segoe UI Variable Display", 25, "bold"),
        )
        style.configure(
            "Section.TLabel",
            background=c["surface"],
            foreground=c["text"],
            font=("Segoe UI Variable Display", 13, "bold"),
        )
        style.configure("CardText.TLabel", background=c["surface"], foreground=c["text"])
        style.configure(
            "TButton",
            background=c["surface_2"],
            foreground=c["text"],
            bordercolor=c["border"],
            padding=(13, 9),
            font=("Segoe UI Variable Text", 10),
        )
        style.map(
            "TButton",
            background=[("active", "#E8EDF4"), ("pressed", "#DDE5EF")],
            foreground=[("disabled", "#A6AFBC")],
        )
        style.configure(
            "Primary.TButton",
            background=c["accent"],
            foreground="#FFFFFF",
            bordercolor=c["accent"],
            padding=(18, 10),
            font=("Segoe UI Variable Text", 10, "bold"),
        )
        style.map(
            "Primary.TButton",
            background=[("active", c["accent_hover"]), ("pressed", "#3E59C9")],
            foreground=[("active", "#FFFFFF")],
        )
        style.configure(
            "Danger.TButton",
            background=c["danger_soft"],
            foreground=c["danger"],
            bordercolor="#F4C8CE",
        )
        style.map("Danger.TButton", background=[("active", "#F8D6DA")])
        style.configure(
            "Nav.TButton",
            background=c["sidebar"],
            foreground=c["muted"],
            borderwidth=0,
            padding=(14, 11),
            anchor="w",
            font=("Segoe UI Variable Text", 10),
        )
        style.map(
            "Nav.TButton",
            background=[("active", "#DDE6FF")],
            foreground=[("active", c["text"])],
        )
        style.configure(
            "NavActive.TButton",
            background=c["surface"],
            foreground=c["accent"],
            bordercolor="#CCD7FA",
            borderwidth=1,
            padding=(14, 11),
            anchor="w",
            font=("Segoe UI Variable Text", 10, "bold"),
        )
        style.map(
            "NavActive.TButton",
            background=[("active", c["surface"])],
            foreground=[("active", c["accent"])],
        )
        style.configure(
            "Status.TLabel",
            background=c["success_soft"],
            foreground=c["success"],
            padding=(10, 5),
            font=("Segoe UI Variable Text", 9, "bold"),
        )
        style.configure("TCheckbutton", background=c["surface"], foreground=c["text"])
        style.configure(
            "TEntry",
            fieldbackground=c["surface_2"],
            foreground=c["text"],
            insertcolor=c["text"],
            bordercolor=c["border"],
            padding=7,
        )
        style.configure(
            "TCombobox",
            fieldbackground=c["surface_2"],
            foreground=c["text"],
            bordercolor=c["border"],
            padding=5,
        )
        style.configure(
            "TLabelframe", background=c["surface"], foreground=c["muted"], bordercolor=c["border"]
        )
        style.configure(
            "TLabelframe.Label",
            background=c["surface"],
            foreground=c["muted"],
            font=("Segoe UI", 9, "bold"),
        )
        style.configure(
            "Treeview",
            background=c["surface"],
            foreground=c["text"],
            fieldbackground=c["surface"],
            rowheight=40,
            borderwidth=0,
            font=("Segoe UI Variable Text", 9),
        )
        style.configure(
            "Treeview.Heading",
            background=c["surface_2"],
            foreground=c["muted"],
            bordercolor=c["border"],
            padding=(8, 9),
            font=("Segoe UI Variable Text", 9, "bold"),
        )
        style.map(
            "Treeview",
            background=[("selected", c["accent_soft"])],
            foreground=[("selected", c["text"])],
        )
        style.configure("Hidden.TNotebook", background=c["background"], borderwidth=0)
        style.layout("Hidden.TNotebook.Tab", [])

    def _build_shell(self) -> None:
        root = ttk.Frame(self, padding=18)
        root.pack(fill="both", expand=True)
        root.columnconfigure(1, weight=1)
        root.rowconfigure(0, weight=1)
        root.columnconfigure(0, minsize=258)
        nav = ttk.Frame(root, style="Sidebar.TFrame", padding=(18, 20))
        nav.grid(row=0, column=0, sticky="nsew", padx=(0, 18))
        brand = ttk.Frame(nav, style="Sidebar.TFrame")
        brand.pack(fill="x", pady=(0, 28))
        badge = tk.Label(
            brand,
            text="T",
            background=self.COLORS["accent"],
            foreground="#FFFFFF",
            font=("Segoe UI Variable Display", 16, "bold"),
            width=2,
            height=1,
        )
        badge.pack(side="left", padx=(0, 10))
        brand_text = ttk.Frame(brand, style="Sidebar.TFrame")
        brand_text.pack(side="left")
        ttk.Label(
            brand_text,
            text="Transcript",
            style="Sidebar.TLabel",
            font=("Segoe UI Variable Display", 16, "bold"),
        ).pack(anchor="w")
        ttk.Label(brand_text, text="V10.2.4 · 100 % local", style="SidebarMuted.TLabel").pack(
            anchor="w"
        )
        ttk.Label(
            nav,
            text="ESPACE DE TRAVAIL",
            style="SidebarMuted.TLabel",
            font=("Segoe UI Variable Text", 8, "bold"),
        ).pack(anchor="w", padx=10, pady=(0, 7))
        self.nav_buttons: list[ttk.Button] = []
        for label, index in (
            ("＋   Nouvelle transcription", 0),
            ("◷   File d’attente", 1),
            ("▣   Résultats", 2),
            ("♙   Intervenants", 3),
            ("↺   Historique", 4),
            ("⚙   Préférences", 5),
            ("≡   Journaux techniques", 6),
            ("●   Direct micro", 7),
        ):
            button = ttk.Button(
                nav,
                text=label,
                style="Nav.TButton",
                command=lambda i=index: self._select_page(i),
            )
            button.pack(fill="x", pady=2)
            self.nav_buttons.append(button)
        help_box = tk.Frame(nav, background=self.COLORS["accent_soft"], padx=14, pady=13)
        help_box.pack(side="bottom", fill="x")
        tk.Label(
            help_box,
            text="Conseil qualité",
            background=self.COLORS["accent_soft"],
            foreground=self.COLORS["accent"],
            font=("Segoe UI Variable Text", 9, "bold"),
        ).pack(anchor="w")
        tk.Label(
            help_box,
            text="Le profil Précision est idéal pour\nles réunions et les noms propres.",
            background=self.COLORS["accent_soft"],
            foreground=self.COLORS["text"],
            font=("Segoe UI Variable Text", 9),
            justify="left",
        ).pack(anchor="w", pady=(5, 0))
        main = ttk.Frame(root)
        main.grid(row=0, column=1, sticky="nsew")
        main.columnconfigure(0, weight=1)
        main.rowconfigure(1, weight=1)
        header = ttk.Frame(main)
        header.grid(row=0, column=0, sticky="ew", pady=(4, 20))
        header.columnconfigure(0, weight=1)
        ttk.Label(header, text="VOTRE ESPACE AUDIO", style="Eyebrow.TLabel").grid(
            row=0, column=0, sticky="w"
        )
        self.header_title = ttk.Label(
            header, text="Préparer une transcription", style="PageTitle.TLabel"
        )
        self.header_title.grid(row=1, column=0, sticky="w", pady=(2, 0))
        self.header_subtitle = ttk.Label(
            header,
            text="Ajoutez vos fichiers, choisissez le niveau de précision, puis lancez.",
            style="Muted.TLabel",
        )
        self.header_subtitle.grid(row=2, column=0, sticky="w", pady=(4, 0))
        self.status_label = ttk.Label(header, text="●  Prêt · moteur local", style="Status.TLabel")
        self.status_label.grid(row=1, column=1, sticky="e")
        self.tabs = ttk.Notebook(main, style="Hidden.TNotebook")
        self.tabs.grid(row=1, column=0, sticky="nsew")
        self.page_new = ttk.Frame(self.tabs, padding=4)
        self.page_queue = ttk.Frame(self.tabs, padding=4)
        self.page_results = ttk.Frame(self.tabs, padding=4)
        self.page_speakers = ttk.Frame(self.tabs, padding=4)
        self.page_history = ttk.Frame(self.tabs, padding=4)
        self.page_settings = ttk.Frame(self.tabs, padding=4)
        self.page_logs = ttk.Frame(self.tabs, padding=4)
        self.page_live = ttk.Frame(self.tabs, padding=4)
        for page, label in (
            (self.page_new, "Nouvelle"),
            (self.page_queue, "File"),
            (self.page_results, "Résultats"),
            (self.page_speakers, "Intervenants"),
            (self.page_history, "Historique"),
            (self.page_settings, "Paramètres"),
            (self.page_logs, "Journaux"),
            (self.page_live, "Direct"),
        ):
            self.tabs.add(page, text=label)
        self.tabs.bind("<<NotebookTabChanged>>", self._tab_changed)
        self._select_page(0)

    def _card(
        self, parent: tk.Misc, row: int, column: int, title: str, subtitle: str = ""
    ) -> ttk.Frame:
        outer = ttk.Frame(parent, style="CardContainer.TFrame", padding=18)
        outer.grid(row=row, column=column, sticky="nsew", padx=7, pady=7)
        header = ttk.Frame(outer, style="Card.TFrame")
        header.pack(fill="x")
        ttk.Label(header, text=title, style="Section.TLabel").pack(anchor="w")
        if subtitle:
            ttk.Label(
                header, text=subtitle, style="CardText.TLabel", foreground=self.COLORS["muted"]
            ).pack(anchor="w", pady=(4, 12))
        content = ttk.Frame(outer, style="Card.TFrame")
        content.pack(fill="both", expand=True)
        return content

    def _build_new_page(self) -> None:
        page = self.page_new
        page.columnconfigure(0, weight=1)
        page.columnconfigure(1, weight=1)
        page.rowconfigure(1, weight=1)
        steps = ttk.Frame(page)
        steps.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 12))
        for i, (number, label, background, foreground) in enumerate(
            (
                ("01", "Préparer", self.COLORS["accent_soft"], self.COLORS["accent"]),
                ("02", "Transcrire", self.COLORS["success_soft"], self.COLORS["success"]),
                ("03", "Vérifier les voix", self.COLORS["coral_soft"], self.COLORS["coral"]),
                ("04", "Exporter", self.COLORS["warning_soft"], self.COLORS["warning"]),
            )
        ):
            steps.columnconfigure(i, weight=1)
            box = tk.Frame(
                steps,
                background=background,
                padx=14,
                pady=10,
                highlightthickness=1,
                highlightbackground=background,
            )
            box.grid(row=0, column=i, sticky="ew", padx=3)
            tk.Label(
                box,
                text=number,
                foreground=foreground,
                background=background,
                font=("Cascadia Mono", 9, "bold"),
            ).pack(anchor="w")
            tk.Label(
                box,
                text=label,
                foreground=self.COLORS["text"],
                background=background,
                font=("Segoe UI Variable Text", 10, "bold"),
            ).pack(anchor="w", pady=(2, 0))
        files = self._card(
            page,
            1,
            0,
            "Vos fichiers",
            "Audio ou vidéo : les originaux restent toujours intacts.",
        )
        files.columnconfigure(0, weight=1)
        files.rowconfigure(1, weight=1)
        ttk.Button(
            files,
            text="＋  Ajouter audio ou vidéo",
            style="Primary.TButton",
            command=self._add_files,
        ).grid(row=0, column=0, sticky="w", pady=(2, 14))
        self.file_tree = ttk.Treeview(
            files, columns=("name", "format", "size", "state"), show="headings", height=5
        )
        self.file_tree.heading("name", text="Fichier")
        self.file_tree.heading("format", text="Format")
        self.file_tree.heading("size", text="Taille")
        self.file_tree.heading("state", text="État")
        self.file_tree.column("name", width=340)
        self.file_tree.column("format", width=80)
        self.file_tree.column("size", width=95)
        self.file_tree.column("state", width=120)
        self.file_tree.grid(row=1, column=0, sticky="nsew")
        self._configure_status_tags(self.file_tree)
        file_actions = ttk.Frame(files, style="Card.TFrame")
        file_actions.grid(row=2, column=0, sticky="ew", pady=(12, 0))
        ttk.Button(file_actions, text="Retirer la sélection", command=self._remove_selected).pack(
            side="left"
        )
        ttk.Button(
            file_actions,
            text="Lancer la transcription  →",
            style="Primary.TButton",
            command=self._start,
        ).pack(side="right")
        options = self._card(
            page,
            1,
            1,
            "Réglages intelligents",
            "Le profil recommandé donne la priorité à la justesse du texte.",
        )
        options.columnconfigure(0, weight=1)
        options.columnconfigure(1, weight=1)
        engine_value = (
            self.settings.engine
            if self.settings.engine
            in {"auto", "faster-whisper", "openai-whisper", "transformers"}
            else "auto"
        )
        self.preset_var = tk.StringVar(value=self.settings.preset)
        self.engine_var = tk.StringVar(value=engine_value)
        self.model_var = tk.StringVar(value=self.settings.model)
        self.lang_var = tk.StringVar(value=self.settings.language)
        self.diar_var = tk.BooleanVar(value=self.settings.diarization)
        self.speaker_count_var = tk.StringVar(value=self.settings.speaker_count)
        self.audio_var = tk.StringVar(value=self.settings.audio_enhancement_mode)
        self.resume_var = tk.BooleanVar(value=self.settings.resume_enabled)
        self.second_pass_var = tk.BooleanVar(value=self.settings.second_pass_enabled)
        self.stereo_var = tk.StringVar(value=self.settings.stereo_mode)
        self.output_var = tk.StringVar(value=self.settings.output_dir)
        self.vocab_var = tk.StringVar(value=", ".join(self.settings.vocabulary))
        self.context_var = tk.StringVar(value=self.settings.context)
        self.participants_var = tk.StringVar(value=", ".join(self.settings.participants))
        self._combo(
            options,
            0,
            "Profil",
            self.preset_var,
            ("Precision", "Équilibré", "Rapide"),
            "Le profil Precision active beam search 8 et les timestamps.",
        )
        self._combo(
            options,
            1,
            "Moteur",
            self.engine_var,
            ("auto", "faster-whisper", "openai-whisper", "transformers"),
            "OpenAI-Whisper utilise CUDA. Sans Triton, seul l'alignement mot à mot est plus lent.",
        )
        self._combo(
            options,
            2,
            "Modèle",
            self.model_var,
            (
                "tiny",
                "base",
                "small",
                "medium",
                "turbo",
                "large-v3",
                "distil-large-v3",
                "parakeet-tdt-0.6b-v3",
                "canary-1b-v2",
                "voxtral-mini-3b",
            ),
            "Un modèle plus grand améliore généralement les noms propres, au prix du temps.",
        )
        self._combo(
            options,
            3,
            "Langue",
            self.lang_var,
            ("auto", "fr", "en", "de", "es"),
            "Choisissez la langue si elle est connue pour réduire les erreurs de détection.",
        )
        self._combo(
            options,
            4,
            "Nombre de voix",
            self.speaker_count_var,
            ("Auto", "2", "3", "4", "5", "6", "7", "8", "9", "10"),
            "Indiquez le nombre réel s'il est connu : cela évite de fusionner des voix proches.",
        )
        self._combo(
            options,
            5,
            "Audio",
            self.audio_var,
            ("Auto (prudent)", "Voix difficile", "Toujours", "Desactive"),
            "Le signal original n'est jamais écrasé.",
        )
        ttk.Checkbutton(options, text="Diarisation locale", variable=self.diar_var).grid(
            row=3, column=0, sticky="w", pady=(10, 4)
        )
        ttk.Checkbutton(
            options,
            text="Seconde passe ciblée",
            variable=self.second_pass_var,
        ).grid(
            row=3,
            column=1,
            sticky="w",
            pady=(10, 4),
            padx=(8, 0),
        )
        ttk.Checkbutton(
            options, text="Reprendre depuis le dernier checkpoint", variable=self.resume_var
        ).grid(row=4, column=0, columnspan=2, sticky="w", pady=4)
        ttk.Label(
            options,
            text="Vocabulaire personnalisé",
            background=self.COLORS["surface"],
            foreground=self.COLORS["text"],
        ).grid(row=5, column=0, columnspan=2, sticky="w", pady=(12, 4))
        ttk.Entry(options, textvariable=self.vocab_var).grid(
            row=6, column=0, columnspan=2, sticky="ew", pady=(0, 3)
        )
        ttk.Label(
            options,
            text="séparez les termes par des virgules",
            background=self.COLORS["surface"],
            foreground=self.COLORS["muted"],
            font=("Segoe UI", 8),
        ).grid(row=7, column=0, columnspan=2, sticky="w")
        self.export_vars = {
            fmt: tk.BooleanVar(value=fmt in {"txt", "json", "srt"})
            for fmt in ("txt", "md", "report", "json", "csv", "srt", "vtt")
        }
        ttk.Label(
            options,
            text="Formats de sortie",
            background=self.COLORS["surface"],
            foreground=self.COLORS["text"],
        ).grid(row=8, column=0, columnspan=2, sticky="w", pady=(12, 4))
        export_row = ttk.Frame(options, style="Card.TFrame")
        export_row.grid(row=9, column=0, columnspan=2, sticky="w")
        for index, (fmt, variable) in enumerate(self.export_vars.items()):
            ttk.Checkbutton(export_row, text=fmt.upper(), variable=variable).grid(
                row=index // 4,
                column=index % 4,
                sticky="w",
                padx=(0, 12),
                pady=2,
            )

    def _combo(
        self,
        parent: ttk.Frame,
        row: int,
        label: str,
        variable: tk.StringVar,
        values: tuple[str, ...],
        hint: str,
    ) -> None:
        field = ttk.Frame(parent, style="Card.TFrame")
        field.grid(
            row=row // 2,
            column=row % 2,
            sticky="ew",
            padx=(0, 8) if row % 2 == 0 else (8, 0),
            pady=(0, 9),
        )
        ttk.Label(
            field,
            text=label,
            background=self.COLORS["surface"],
            foreground=self.COLORS["text"],
        ).pack(anchor="w", pady=(0, 4))
        combo = ttk.Combobox(
            field, textvariable=variable, values=values, state="readonly", width=18
        )
        combo.pack(fill="x")
        self._add_tooltip(combo, hint)

    def _add_tooltip(self, widget: tk.Widget, text: str) -> None:
        widget.bind(
            "<Enter>",
            lambda _event, target=widget, content=text: self._schedule_tooltip(target, content),
            add="+",
        )
        widget.bind("<Leave>", lambda _event: self._hide_tooltip(), add="+")
        widget.bind("<ButtonPress>", lambda _event: self._hide_tooltip(), add="+")

    def _schedule_tooltip(self, widget: tk.Widget, text: str) -> None:
        self._hide_tooltip()
        self._tooltip_after_id = self.after(450, lambda: self._show_tooltip(widget, text))

    def _show_tooltip(self, widget: tk.Widget, text: str) -> None:
        self._tooltip_after_id = None
        tooltip = tk.Toplevel(self)
        tooltip.wm_overrideredirect(True)
        tooltip.wm_geometry(
            f"+{widget.winfo_rootx()}+{widget.winfo_rooty() + widget.winfo_height() + 6}"
        )
        tk.Label(
            tooltip,
            text=text,
            background=self.COLORS["text"],
            foreground="#FFFFFF",
            padx=10,
            pady=7,
            justify="left",
            wraplength=300,
            font=("Segoe UI Variable Text", 9),
        ).pack()
        self._tooltip_window = tooltip

    def _hide_tooltip(self) -> None:
        if self._tooltip_after_id is not None:
            self.after_cancel(self._tooltip_after_id)
            self._tooltip_after_id = None
        if self._tooltip_window is not None:
            self._tooltip_window.destroy()
            self._tooltip_window = None

    def _build_live_page(self) -> None:
        page = self.page_live
        page.columnconfigure(0, weight=1)
        page.rowconfigure(1, weight=1)
        card = self._card(
            page,
            0,
            0,
            "Transcription directe",
            "Le microphone est enregistré dans un WAV pendant que Whisper transcrit par fenêtres de 8 secondes.",
        )
        card.columnconfigure(0, weight=1)
        self.live_status_var = tk.StringVar(value="Prêt à enregistrer")
        ttk.Label(card, textvariable=self.live_status_var, style="Muted.TLabel").grid(
            row=0, column=0, sticky="w"
        )
        actions = ttk.Frame(card, style="Card.TFrame")
        actions.grid(row=1, column=0, sticky="ew", pady=(14, 10))
        self.live_start_button = ttk.Button(
            actions,
            text="Démarrer l’enregistrement",
            style="Primary.TButton",
            command=self._start_live,
        )
        self.live_start_button.pack(side="left")
        self.live_stop_button = ttk.Button(
            actions,
            text="Arrêter et finaliser",
            style="Danger.TButton",
            command=self._stop_live,
            state="disabled",
        )
        self.live_stop_button.pack(side="left", padx=8)
        self.live_text = tk.Text(
            page,
            height=18,
            wrap="word",
            background="#FBFCFE",
            foreground=self.COLORS["text"],
            relief="solid",
            borderwidth=1,
            padx=16,
            pady=14,
            font=("Segoe UI Variable Text", 11),
        )
        self.live_text.grid(row=1, column=0, sticky="nsew", padx=7, pady=7)

    def _start_live(self) -> None:
        if self.live_service and self.live_service.running:
            return
        engine = WhisperEngine(self.engine_var.get())
        available, reason = engine.available_for(self.model_var.get())
        if not available:
            messagebox.showwarning("Moteur indisponible", reason)
            return
        output_dir = Path(self.output_var.get()) if self.output_var.get() else Path.cwd()
        output = output_dir / f"enregistrement_{time.strftime('%Y%m%d_%H%M%S')}.wav"
        vocabulary = [value.strip() for value in self.vocab_var.get().split(",") if value.strip()]
        participants = [value.strip() for value in self.participants_var.get().split(",") if value.strip()]
        profile = replace(
            profile_for(self.preset_var.get(), vocabulary, self.context_var.get().strip(), participants),
            word_timestamps=False,
            condition_on_previous_text=False,
        )
        self.live_text.delete("1.0", "end")
        while not self.live_events.empty():
            self.live_events.get_nowait()
        self.live_status_var.set(f"Initialisation · {reason}")
        self.live_start_button.configure(state="disabled")
        self.live_stop_button.configure(state="normal")
        self.live_service = LiveTranscriber()
        try:
            self.live_service.start(
                output,
                engine,
                self.lang_var.get(),
                self.model_var.get(),
                profile,
                lambda text, final: self.live_events.put(("text", (text, final))),
                lambda message: self.live_events.put(("status", message)),
                lambda message: self.live_events.put(("error", message)),
                lambda path, segments: self.live_events.put(("finished", (path, segments))),
            )
        except Exception as exc:
            self._live_error(str(exc))

    def _stop_live(self) -> None:
        if self.live_service:
            self.live_service.stop()
            self.live_status_var.set("Arrêt demandé · finalisation en cours…")
            self.live_stop_button.configure(state="disabled")

    def _live_text_update(self, text: str, final: bool) -> None:
        if final:
            self.live_text.delete("1.0", "end")
        self.live_text.insert("end", text + "\n")
        self.live_text.see("end")

    def _live_error(self, message: str) -> None:
        self.live_status_var.set(f"Erreur · {message}")
        self.live_start_button.configure(state="normal")
        self.live_stop_button.configure(state="disabled")
        self._log(f"Direct micro — {message}")

    def _drain_live_events(self) -> None:
        try:
            while True:
                kind, payload = self.live_events.get_nowait()
                if kind == "text":
                    text, final = payload
                    self._live_text_update(str(text), bool(final))
                elif kind == "status":
                    self.live_status_var.set(str(payload))
                elif kind == "error":
                    self._live_error(str(payload))
                elif kind == "finished":
                    path, segments = payload
                    self._live_finished(Path(path), segments)
        except queue.Empty:
            pass
        finally:
            self.after(100, self._drain_live_events)

    def _live_finished(self, audio_path: Path, segments: list[object]) -> None:
        paths = [export_segments(segments, audio_path, audio_path.parent, fmt) for fmt in ("txt", "json", "srt")]
        self.live_status_var.set(f"Terminé · audio et {len(paths)} exports enregistrés")
        self.live_start_button.configure(state="normal")
        self.live_stop_button.configure(state="disabled")
        self._log(f"Direct terminé : {audio_path.name}")

    def _build_queue_page(self) -> None:
        page = self.page_queue
        page.columnconfigure(0, weight=1)
        page.rowconfigure(2, weight=1)
        bar = ttk.Frame(page)
        bar.grid(row=0, column=0, sticky="ew", pady=(0, 12))
        bar.columnconfigure(0, weight=1)
        ttk.Label(
            bar,
            text="Suivez chaque fichier en direct. Vous pouvez continuer à utiliser l’application.",
            style="Muted.TLabel",
        ).grid(row=0, column=0, sticky="w")
        ttk.Button(bar, text="Relancer les erreurs", command=self._retry_errors).grid(
            row=0, column=1, padx=4
        )
        ttk.Button(
            bar, text="Annuler la sélection", style="Danger.TButton", command=self._cancel_selected
        ).grid(row=0, column=2, padx=4)
        self.queue_progress_var = tk.DoubleVar(value=0.0)
        self.queue_activity_var = tk.StringVar(value="Aucun traitement en cours")
        progress_frame = ttk.Frame(page)
        progress_frame.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        progress_frame.columnconfigure(0, weight=1)
        ttk.Progressbar(
            progress_frame,
            variable=self.queue_progress_var,
            maximum=100.0,
            mode="determinate",
        ).grid(row=0, column=0, sticky="ew", padx=(0, 12))
        ttk.Label(
            progress_frame,
            textvariable=self.queue_activity_var,
            style="Muted.TLabel",
            width=48,
        ).grid(row=0, column=1, sticky="e")
        self.queue_tree = ttk.Treeview(
            page, columns=("file", "stage", "status", "progress", "engine"), show="headings"
        )
        for col, text in (
            ("file", "Fichier"),
            ("stage", "Étape"),
            ("status", "État"),
            ("progress", "Progression"),
            ("engine", "Moteur"),
        ):
            self.queue_tree.heading(col, text=text)
        self.queue_tree.column("file", width=350)
        self.queue_tree.column("stage", width=220)
        self.queue_tree.column("status", width=120)
        self.queue_tree.column("progress", width=110)
        self.queue_tree.column("engine", width=135)
        self.queue_tree.grid(row=2, column=0, sticky="nsew")
        self._configure_status_tags(self.queue_tree)
        self.queue_tree.bind("<Double-1>", self._open_selected_result)

    def _build_results_page(self) -> None:
        page = self.page_results
        page.columnconfigure(0, weight=1)
        page.rowconfigure(1, weight=1)
        toolbar = ttk.Frame(page)
        toolbar.grid(row=0, column=0, sticky="ew", pady=(0, 12))
        toolbar.columnconfigure(0, weight=1)
        self.result_title = ttk.Label(
            toolbar, text="Sélectionnez une transcription terminée", style="Muted.TLabel"
        )
        self.result_title.grid(row=0, column=0, columnspan=2, sticky="w")
        self.review_only_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            toolbar,
            text="Afficher uniquement les passages à vérifier",
            variable=self.review_only_var,
            command=self._refresh_active_result,
        ).grid(row=1, column=0, sticky="w", pady=(10, 0))
        actions = ttk.Frame(toolbar)
        actions.grid(row=1, column=1, sticky="e", pady=(10, 0))
        ttk.Button(
            actions,
            text="Ouvrir le dossier",
            style="Primary.TButton",
            command=self._open_output_folder,
        ).pack(side="right", padx=(4, 0))
        ttk.Button(actions, text="Réexporter", command=self._reexport_active_job).pack(
            side="right", padx=4
        )
        ttk.Button(actions, text="Attribuer une voix", command=self._assign_selected_speaker).pack(
            side="right", padx=4
        )
        ttk.Button(actions, text="Modifier le segment", command=self._edit_selected_segment).pack(
            side="right", padx=4
        )
        self.segment_tree = ttk.Treeview(
            page, columns=("time", "speaker", "confidence", "text"), show="headings"
        )
        for column, label in (
            ("time", "Horodatage"),
            ("speaker", "Intervenant"),
            ("confidence", "Confiance"),
            ("text", "Texte"),
        ):
            self.segment_tree.heading(column, text=label)
        self.segment_tree.column("time", width=130, stretch=False)
        self.segment_tree.column("speaker", width=150, stretch=False)
        self.segment_tree.column("confidence", width=90, stretch=False)
        self.segment_tree.column("text", width=650)
        self.segment_tree.grid(row=1, column=0, sticky="nsew")
        self.segment_tree.tag_configure(
            "low_confidence",
            background=self.COLORS["warning_soft"],
            foreground=self.COLORS["warning"],
        )
        self.segment_tree.bind("<Double-1>", lambda _event: self._edit_selected_segment())

    def _build_speakers_page(self) -> None:
        page = self.page_speakers
        page.columnconfigure(0, weight=1)
        page.rowconfigure(1, weight=1)
        info = tk.Frame(
            page,
            background=self.COLORS["coral_soft"],
            padx=14,
            pady=11,
            highlightthickness=1,
            highlightbackground="#F4D6CC",
        )
        info.grid(row=0, column=0, sticky="ew", pady=(0, 12))
        tk.Label(
            info,
            text="Les voix sont regroupées automatiquement. Vous gardez toujours le dernier mot sur les noms.",
            background=self.COLORS["coral_soft"],
            foreground=self.COLORS["coral"],
            font=("Segoe UI Variable Text", 9, "bold"),
        ).pack(anchor="w")
        card = ttk.Frame(page, style="CardContainer.TFrame", padding=18)
        card.grid(row=1, column=0, sticky="nsew")
        card.columnconfigure(0, weight=1)
        card.rowconfigure(1, weight=1)
        ttk.Label(card, text="Correspondances de voix", style="Section.TLabel").grid(
            row=0, column=0, sticky="w"
        )
        ttk.Label(
            card,
            text="Attribuez un nom, confirmez la suggestion ou laissez le label SPEAKER intact.",
            background=self.COLORS["surface"],
            foreground=self.COLORS["muted"],
        ).grid(row=0, column=1, sticky="e")
        self.speaker_tree = ttk.Treeview(
            card,
            columns=("voice", "name", "duration", "confidence", "source"),
            show="headings",
        )
        for col, text in (
            ("voice", "Voix détectée"),
            ("name", "Nom affiché"),
            ("duration", "Temps de parole"),
            ("confidence", "Confiance"),
            ("source", "Provenance"),
        ):
            self.speaker_tree.heading(col, text=text)
        self.speaker_tree.column("voice", width=200)
        self.speaker_tree.column("name", width=260)
        self.speaker_tree.column("duration", width=130)
        self.speaker_tree.column("confidence", width=130)
        self.speaker_tree.column("source", width=280)
        self.speaker_tree.grid(row=1, column=0, columnspan=2, sticky="nsew", pady=(14, 14))
        ttk.Button(
            card,
            text="Renommer / fusionner les voix",
            style="Primary.TButton",
            command=self._rename_speaker,
        ).grid(row=2, column=0, sticky="w")
        ttk.Label(
            card,
            text="Une identification vocale automatique reste une suggestion locale à confirmer.",
            background=self.COLORS["surface"],
            foreground=self.COLORS["warning"],
        ).grid(row=2, column=1, sticky="e")

    def _build_history_page(self) -> None:
        page = self.page_history
        page.columnconfigure(0, weight=1)
        page.rowconfigure(1, weight=1)
        ttk.Label(
            page,
            text="Retrouvez vos traitements précédents. Double-cliquez sur une ligne pour rouvrir le résultat.",
            style="Muted.TLabel",
        ).grid(row=0, column=0, sticky="w", pady=(0, 14))
        history_card = ttk.Frame(page, style="CardContainer.TFrame", padding=1)
        history_card.grid(row=1, column=0, sticky="nsew")
        history_card.columnconfigure(0, weight=1)
        history_card.rowconfigure(0, weight=1)
        self.history_tree = ttk.Treeview(
            history_card, columns=("file", "status", "model"), show="headings"
        )
        [
            self.history_tree.heading(c, text=t)
            for c, t in (("file", "Fichier"), ("status", "État"), ("model", "Modèle"))
        ]
        self.history_tree.column("file", width=470)
        self.history_tree.column("status", width=150)
        self.history_tree.column("model", width=260)
        self.history_tree.grid(row=0, column=0, sticky="nsew")
        self._configure_status_tags(self.history_tree)
        self.history_tree.bind("<Double-1>", self._open_history_result)

    def _build_settings_page(self) -> None:
        page = self.page_settings
        page.columnconfigure(0, weight=1)
        card = self._card(
            page,
            0,
            0,
            "Préférences",
            "Les paramètres historiques V9.5 sont importés sans écraser les fichiers existants.",
        )
        card.columnconfigure(1, weight=1)
        ttk.Label(
            card,
            text="Dossier de sortie",
            background=self.COLORS["surface"],
            foreground=self.COLORS["text"],
        ).grid(row=0, column=0, sticky="w", pady=8)
        ttk.Entry(card, textvariable=self.output_var).grid(row=0, column=1, sticky="ew", pady=8)
        ttk.Button(card, text="Choisir…", command=self._choose_output).grid(row=0, column=2, padx=8)
        ttk.Label(
            card,
            text="Contexte métier",
            background=self.COLORS["surface"],
            foreground=self.COLORS["text"],
        ).grid(row=1, column=0, sticky="w", pady=8)
        ttk.Entry(card, textvariable=self.context_var).grid(
            row=1, column=1, columnspan=2, sticky="ew", pady=8
        )
        ttk.Label(
            card,
            text="Participants",
            background=self.COLORS["surface"],
            foreground=self.COLORS["text"],
        ).grid(row=2, column=0, sticky="w", pady=8)
        ttk.Entry(card, textvariable=self.participants_var).grid(
            row=2, column=1, columnspan=2, sticky="ew", pady=8
        )
        ttk.Label(
            card,
            text="Gestion des canaux",
            background=self.COLORS["surface"],
            foreground=self.COLORS["text"],
        ).grid(row=3, column=0, sticky="w", pady=8)
        ttk.Combobox(
            card,
            textvariable=self.stereo_var,
            values=("Auto", "Mono", "Séparer"),
            state="readonly",
        ).grid(row=3, column=1, sticky="ew", pady=8)
        ttk.Label(
            card,
            text="Auto sépare uniquement deux pistes réellement différentes.",
            background=self.COLORS["surface"],
            foreground=self.COLORS["muted"],
        ).grid(row=4, column=1, columnspan=2, sticky="w")
        ttk.Button(
            card,
            text="Sauvegarder les préférences",
            style="Primary.TButton",
            command=self._save_settings,
        ).grid(row=5, column=0, columnspan=3, sticky="w", pady=(18, 0))

    def _build_logs_page(self) -> None:
        page = self.page_logs
        page.columnconfigure(0, weight=1)
        page.rowconfigure(0, weight=1)
        self.log_text = tk.Text(
            page,
            background="#FBFCFE",
            foreground="#40516B",
            insertbackground=self.COLORS["text"],
            selectbackground=self.COLORS["accent_soft"],
            selectforeground=self.COLORS["text"],
            relief="solid",
            borderwidth=1,
            highlightthickness=0,
            wrap="word",
            padx=16,
            pady=14,
            font=("Cascadia Mono", 10),
        )
        self.log_text.grid(row=0, column=0, sticky="nsew")
        ttk.Button(
            page, text="Effacer l'affichage", command=lambda: self.log_text.delete("1.0", "end")
        ).grid(row=1, column=0, sticky="w", pady=10)

    def _tab_changed(self, _event: tk.Event | None) -> None:
        labels = [
            "Préparer une transcription",
            "File d’attente",
            "Résultats et corrections",
            "Identifier les intervenants",
            "Votre historique",
            "Préférences",
            "Journaux techniques",
            "Transcription directe",
        ]
        subtitles = [
            "Ajoutez vos fichiers, choisissez le niveau de précision, puis lancez.",
            "Suivez l’avancement de vos fichiers sans bloquer l’application.",
            "Relisez, corrigez et exportez votre transcription.",
            "Donnez des noms clairs aux voix détectées et fusionnez-les si besoin.",
            "Tous vos projets restent disponibles sur cet ordinateur.",
            "Choisissez vos réglages par défaut et votre dossier de sortie.",
            "Consultez les détails techniques utiles au diagnostic.",
            "Enregistrez le microphone et transcrivez-le progressivement.",
        ]
        index = self.tabs.index(self.tabs.select())
        self.header_title.configure(text=labels[index])
        self.header_subtitle.configure(text=subtitles[index])
        for button_index, button in enumerate(self.nav_buttons):
            button.configure(style="NavActive.TButton" if button_index == index else "Nav.TButton")

    def _select_page(self, index: int) -> None:
        self.tabs.select(index)
        self._tab_changed(None)

    def _configure_status_tags(self, tree: ttk.Treeview) -> None:
        tree.tag_configure(
            "completed",
            background=self.COLORS["success_soft"],
            foreground=self.COLORS["success"],
        )
        tree.tag_configure(
            "error",
            background=self.COLORS["danger_soft"],
            foreground=self.COLORS["danger"],
        )
        tree.tag_configure(
            "active",
            background=self.COLORS["accent_soft"],
            foreground=self.COLORS["accent"],
        )
        tree.tag_configure(
            "queued",
            background=self.COLORS["surface_2"],
            foreground=self.COLORS["muted"],
        )

    @staticmethod
    def _status_tag(status: JobStatus) -> str:
        if status == JobStatus.COMPLETED:
            return "completed"
        if status in {JobStatus.ERROR, JobStatus.CANCELLED}:
            return "error"
        if status in {
            JobStatus.PREPARING,
            JobStatus.TRANSCRIBING,
            JobStatus.DIARIZING,
            JobStatus.EXPORTING,
        }:
            return "active"
        return "queued"

    def _add_files(self) -> None:
        paths = filedialog.askopenfilenames(
            title="Ajouter des fichiers",
            filetypes=(
                ("Audio / vidéo", "*.wav *.mp3 *.m4a *.mp4 *.flac *.webm *.mkv"),
                ("Tous les fichiers", "*.*"),
            ),
        )
        for name in paths:
            source = Path(name)
            job = TranscriptionJob(
                source=source,
                engine=self.engine_var.get(),
                model=self.model_var.get(),
                language=self.lang_var.get(),
                diarization=self.diar_var.get(),
                speaker_count=self.speaker_count_var.get(),
                preset=self.preset_var.get(),
                audio_enhancement_mode=self.audio_var.get(),
                resume_enabled=self.resume_var.get(),
                vocabulary=[v.strip() for v in self.vocab_var.get().split(",") if v.strip()],
                context=self.context_var.get().strip(),
                participants=[
                    name.strip() for name in self.participants_var.get().split(",") if name.strip()
                ],
                second_pass_enabled=self.second_pass_var.get(),
                stereo_mode=self.stereo_var.get(),
                exports=[f for f, value in self.export_vars.items() if value.get()]
                if hasattr(self, "export_vars")
                else ["txt", "json", "srt"],
                output_dir=self.output_var.get(),
            )
            self.jobs[job.id] = job
            self.file_tree.insert(
                "",
                "end",
                iid=job.id,
                tags=(self._status_tag(job.status),),
                values=(
                    job.display_name,
                    source.suffix.upper().lstrip("."),
                    self._file_size(source),
                    job.status.value,
                ),
            )
            self._log(f"Ajouté à la file : {source.name}")

    def _file_size(self, source: Path) -> str:
        try:
            size = source.stat().st_size / (1024 * 1024)
            return f"{size:.1f} Mo"
        except OSError:
            return "—"

    def _remove_selected(self) -> None:
        for item in self.file_tree.selection():
            self.jobs.pop(item, None)
            self.file_tree.delete(item)

    def _start(self) -> None:
        if not self.jobs:
            messagebox.showinfo("File vide", "Ajoutez au moins un fichier audio ou vidéo.")
            return
        engine = WhisperEngine(self.engine_var.get())
        available, reason = engine.available_for(self.model_var.get())
        if not available:
            messagebox.showwarning("Moteur indisponible", reason)
            return
        if self.model_var.get() in {
            "parakeet-tdt-0.6b-v3",
            "canary-1b-v2",
            "voxtral-mini-3b",
        } and self.diar_var.get():
            messagebox.showwarning(
                "Diarisation indisponible avec ce modèle",
                "Ces modèles sont ajoutés en mode transcription segmentée. "
                "Désactivez la diarisation ou choisissez Whisper large-v3 pour séparer les voix.",
            )
            return
        self.status_label.configure(text=f"●  {reason}")
        self._log(f"Backend sélectionné : {reason}")
        if self.diar_var.get():
            diar_available, diar_reason = LocalSpeakerDiarizer().available()
            if not diar_available:
                messagebox.showwarning(
                    "Diarisation indisponible",
                    diar_reason
                    + ". Désactivez la diarisation ou installez les dépendances locales.",
                )
                return
        self.queue_service.engine = engine
        for job_id in self.file_tree.get_children():
            job = self.jobs[job_id]
            if job.status in {JobStatus.QUEUED, JobStatus.ERROR}:
                self.queue_service.submit(job)
        self._select_page(1)

    def _retry_errors(self) -> None:
        for job in self.jobs.values():
            if job.status == JobStatus.ERROR:
                job.status, job.error = JobStatus.QUEUED, None
                self.queue_service.submit(job)

    def _cancel_selected(self) -> None:
        for item in self.queue_tree.selection():
            self.queue_service.cancel(item)
            self._log(f"Annulation demandée : {self.jobs[item].display_name}")

    def _drain_events(self) -> None:
        try:
            while True:
                try:
                    job = self.events.get_nowait()
                except queue.Empty:
                    break
                try:
                    self.jobs[job.id] = job
                    self.active_job_id = job.id
                    backend = job.runtime_device or job.engine
                    raw_progress = float(job.progress)
                    progress = (
                        max(0.0, min(100.0, raw_progress * 100.0))
                        if math.isfinite(raw_progress)
                        else 0.0
                    )
                    self.queue_progress_var.set(progress)
                    activity = f"{job.stage} · {progress:.0f}%"
                    if job.error:
                        activity = f"{activity} · {job.error}"
                    self.queue_activity_var.set(activity)
                    values = (job.display_name, job.stage, job.status.value, f"{progress:.0f}%", backend)
                    if self.queue_tree.exists(job.id):
                        self.queue_tree.item(job.id, values=values, tags=(self._status_tag(job.status),))
                    else:
                        self.queue_tree.insert(
                            "",
                            "end",
                            iid=job.id,
                            values=values,
                            tags=(self._status_tag(job.status),),
                        )
                    self._upsert_history(job)
                    if job.status == JobStatus.COMPLETED:
                        self._show_result(job)
                        self._populate_speakers(job)
                        self._log(f"Terminé : {job.display_name} · {len(job.segments)} segments")
                    if job.error:
                        self._log(f"Erreur — {job.display_name} : {job.error}")
                    if self.file_tree.exists(job.id):
                        self.file_tree.item(
                            job.id,
                            tags=(self._status_tag(job.status),),
                            values=(
                                job.display_name,
                                job.source.suffix.upper().lstrip("."),
                                self._file_size(job.source),
                                job.status.value,
                            ),
                        )
                except Exception as exc:
                    # Une tâche malformée ne doit pas arrêter la boucle Tk :
                    # les autres tâches doivent continuer à être visibles.
                    self._log(f"Mise à jour d'une tâche impossible : {exc}")
        finally:
            # Toujours reprogrammer le polling, même si un événement ou un
            # widget a produit une exception inattendue.
            self.after(120, self._drain_events)

    def _populate_speakers(self, job: TranscriptionJob) -> None:
        self.speaker_tree.delete(*self.speaker_tree.get_children())
        voice_ids = sorted(
            {segment.speaker_id or segment.speaker for segment in job.segments if segment.speaker}
        )
        for voice_id in voice_ids:
            related = [
                segment
                for segment in job.segments
                if (segment.speaker_id or segment.speaker) == voice_id
            ]
            display_name = related[0].speaker or voice_id
            duration = sum(max(0.0, segment.end - segment.start) for segment in related)
            speaker_scores = [
                segment.speaker_confidence
                for segment in related
                if segment.speaker_confidence is not None
            ]
            speaker_confidence = (
                sum(speaker_scores) / len(speaker_scores) if speaker_scores else None
            )
            needs_review = any(segment.speaker_uncertain for segment in related)
            self.speaker_tree.insert(
                "",
                "end",
                iid=voice_id,
                values=(
                    voice_id,
                    display_name,
                    self._format_duration(duration),
                    "À vérifier"
                    if needs_review or speaker_confidence is None
                    else f"{speaker_confidence:.0%}",
                    "Diarisation locale · tour court" if needs_review else "Diarisation locale",
                ),
            )

    @staticmethod
    def _format_duration(seconds: float) -> str:
        minutes, remaining = divmod(int(seconds), 60)
        return f"{minutes:02d}:{remaining:02d}"

    def _show_result(self, job: TranscriptionJob) -> None:
        self.active_job_id = job.id
        uncertain_count = sum(
            segment.uncertain or segment.speaker_uncertain for segment in job.segments
        )
        self.result_title.configure(
            text=(
                f"{job.display_name} · {len(job.segments)} segments · "
                f"{uncertain_count} à vérifier · {job.channel_mode} · "
                f"{job.runtime_device or job.engine}"
            )
        )
        self.segment_tree.delete(*self.segment_tree.get_children())
        for index, segment in enumerate(job.segments):
            if self.review_only_var.get() and not (segment.uncertain or segment.speaker_uncertain):
                continue
            confidence = "—" if segment.confidence is None else f"{segment.confidence:.0%}"
            self.segment_tree.insert(
                "",
                "end",
                iid=str(index),
                tags=("low_confidence",)
                if segment.uncertain
                or segment.speaker_uncertain
                or (segment.confidence is not None and segment.confidence < 0.68)
                else (),
                values=(
                    f"{timestamp(segment.start)[:-4]} → {timestamp(segment.end)[:-4]}",
                    segment.speaker or "À vérifier",
                    confidence,
                    segment.text,
                ),
            )

    def _refresh_active_result(self) -> None:
        if self.active_job_id and self.active_job_id in self.jobs:
            self._show_result(self.jobs[self.active_job_id])

    def _open_selected_result(self, _event: tk.Event | None = None) -> None:
        selection = self.queue_tree.selection()
        if selection and selection[0] in self.jobs:
            self._show_result(self.jobs[selection[0]])
            self._select_page(2)

    def _open_history_result(self, _event: tk.Event | None = None) -> None:
        selection = self.history_tree.selection()
        if selection and selection[0] in self.jobs:
            self._show_result(self.jobs[selection[0]])
            self._populate_speakers(self.jobs[selection[0]])
            self._select_page(2)

    def _edit_selected_segment(self) -> None:
        selection = self.segment_tree.selection()
        if not selection or not self.active_job_id:
            return
        job = self.jobs[self.active_job_id]
        index = int(selection[0])
        segment = job.segments[index]
        new_text = simpledialog.askstring(
            "Corriger le segment", "Texte :", initialvalue=segment.text, parent=self
        )
        if new_text is None or not new_text.strip():
            return
        segment.text = new_text.strip()
        segment.manually_edited = True
        self.project_store.save_job(job)
        self._show_result(job)
        self._log(f"Segment {index + 1} corrigé manuellement et sauvegardé")

    def _assign_selected_speaker(self) -> None:
        selection = self.segment_tree.selection()
        if not selection or not self.active_job_id:
            return
        job = self.jobs[self.active_job_id]
        index = int(selection[0])
        segment = job.segments[index]
        speaker = simpledialog.askstring(
            "Attribuer un intervenant",
            "Nom ou label de voix :",
            initialvalue=segment.speaker or "",
            parent=self,
        )
        if speaker is None or not speaker.strip():
            return
        segment.speaker = speaker.strip()
        if not segment.speaker_id:
            matching = next(
                (
                    item.speaker_id
                    for item in job.segments
                    if item.speaker == speaker.strip() and item.speaker_id
                ),
                None,
            )
            segment.speaker_id = matching or f"MANUAL_{index + 1:03d}"
        segment.manually_edited = True
        self.project_store.save_job(job)
        self._show_result(job)
        self._populate_speakers(job)
        self._log(f"Intervenant du segment {index + 1} corrigé et sauvegardé")

    def _reexport_active_job(self) -> None:
        if not self.active_job_id:
            return
        job = self.jobs[self.active_job_id]
        output_dir = Path(job.output_dir) if job.output_dir else job.source.parent
        paths = [export_segments(job.segments, job.source, output_dir, fmt) for fmt in job.exports]
        job.output_paths.extend(str(path) for path in paths)
        self.project_store.save_job(job)
        self._log(f"Réexport terminé : {len(paths)} fichier(s)")

    def _open_output_folder(self) -> None:
        if not self.active_job_id:
            return
        job = self.jobs[self.active_job_id]
        folder = Path(job.output_dir) if job.output_dir else job.source.parent
        if folder.exists() and os.name == "nt":
            os.startfile(str(folder))

    def _load_history(self) -> None:
        active_statuses = {
            JobStatus.PREPARING,
            JobStatus.TRANSCRIBING,
            JobStatus.DIARIZING,
            JobStatus.EXPORTING,
        }
        for job, updated in self.project_store.list_jobs_with_updated():
            if job.status in active_statuses and time.time() - updated > 15 * 60:
                job.status = JobStatus.ERROR
                job.stage = "Traitement interrompu"
                job.error = (
                    "Le processus précédent s'est arrêté. La transcription sauvegardée "
                    "peut être relancée depuis son checkpoint."
                )
                self.project_store.save_job(job)
            if job.raw_segments:
                cleaned, cascades = collapse_repetition_cascades(job.segments, job.raw_segments)
                if cascades and len(cleaned) < len(job.segments):
                    job.segments = cleaned
                    job.stage = "Terminé avec passage(s) à retranscrire"
                    self.project_store.save_job(job)
            self.jobs[job.id] = job
            self._upsert_history(job)

    def _upsert_history(self, job: TranscriptionJob) -> None:
        values = (job.display_name, job.status.value, f"{job.engine} · {job.model}")
        if self.history_tree.exists(job.id):
            self.history_tree.item(job.id, values=values, tags=(self._status_tag(job.status),))
        else:
            self.history_tree.insert(
                "",
                "end",
                iid=job.id,
                values=values,
                tags=(self._status_tag(job.status),),
            )

    def _rename_speaker(self) -> None:
        selection = self.speaker_tree.selection()
        if not selection or not self.active_job_id:
            return
        job = self.jobs[self.active_job_id]
        if len(selection) >= 2:
            target, source = selection[0], selection[1]
            dialog = simpledialog.askstring(
                "Fusionner deux voix",
                f"Nom commun pour {target} et {source} :",
                initialvalue=self.speaker_tree.item(target, "values")[1],
                parent=self,
            )
            if not dialog or not dialog.strip():
                return
            count = merge_speakers(job.segments, source, target, dialog.strip())
            self._log(
                f"Voix {source} fusionnée avec {target} sous « {dialog.strip()} » "
                f"({count} segments)."
            )
        else:
            old = selection[0]
            dialog = simpledialog.askstring(
                "Renommer l'intervenant",
                f"Nom pour {old} :",
                initialvalue=self.speaker_tree.item(old, "values")[1],
                parent=self,
            )
            if not dialog or not dialog.strip():
                return
            count = 0
            for segment in job.segments:
                if (segment.speaker_id or segment.speaker) == old:
                    segment.speaker = dialog.strip()
                    segment.manually_edited = True
                    segment.speaker_uncertain = False
                    count += 1
            self._log(f"Voix {old} renommée en {dialog.strip()} ({count} segments).")
        self.project_store.save_job(job)
        self._populate_speakers(job)
        self._show_result(job)

    def _choose_output(self) -> None:
        path = filedialog.askdirectory(title="Dossier de sortie")
        if path:
            self.output_var.set(path)

    def _save_settings(self) -> None:
        self.settings.output_dir = self.output_var.get()
        self.settings.engine = self.engine_var.get()
        self.settings.model = self.model_var.get()
        self.settings.language = self.lang_var.get()
        self.settings.diarization = self.diar_var.get()
        self.settings.preset = self.preset_var.get()
        self.settings.audio_enhancement_mode = self.audio_var.get()
        self.settings.resume_enabled = self.resume_var.get()
        self.settings.second_pass_enabled = self.second_pass_var.get()
        self.settings.stereo_mode = self.stereo_var.get()
        self.settings.speaker_count = self.speaker_count_var.get()
        self.settings.vocabulary = [
            item.strip() for item in self.vocab_var.get().split(",") if item.strip()
        ]
        self.settings.context = self.context_var.get().strip()
        self.settings.participants = [
            name.strip() for name in self.participants_var.get().split(",") if name.strip()
        ]
        self.settings_store.save(self.settings)
        self._log("Préférences V10.2 sauvegardées")

    def _log(self, text: str) -> None:
        if hasattr(self, "log_text"):
            self.log_text.insert("end", text + "\n")
            self.log_text.see("end")

    def _close(self) -> None:
        if self.live_service:
            self.live_service.stop()
        self._save_settings()
        self.queue_service.shutdown()
        self.destroy()


def main() -> None:
    TranscriptApp().mainloop()


if __name__ == "__main__":
    main()
