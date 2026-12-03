"""Traduit les erreurs techniques en messages compréhensibles.

Chaque explication donne : un titre court, ce qui s'est passé en français
courant, l'action conseillée, et conserve le texte technique complet pour
pouvoir le copier dans un signalement.
"""

from __future__ import annotations

from dataclasses import dataclass
import re


@dataclass(frozen=True)
class ErrorExplanation:
    code: str
    title: str
    message: str
    action: str
    technical: str = ""
    recoverable: bool = True

    def as_text(self) -> str:
        """Texte complet à copier dans un signalement."""

        parts = [f"{self.title} ({self.code})", self.message, f"Action conseillée : {self.action}"]
        if self.technical:
            parts += ["", "Détails techniques :", self.technical]
        return "\n".join(parts)


# Ordre important : du plus spécifique au plus général.
_RULES: tuple[tuple[str, re.Pattern[str], str, str, str], ...] = (
    (
        "cuda-dll",
        re.compile(r"WinError 127|WinError 126|cudnn\w*\.dll|cublas\w*\.dll|could not load library cudnn|"
                   r"cudnn_\w+64_\d|Could not locate cudnn", re.I),
        "Bibliothèques NVIDIA incompatibles",
        "Une bibliothèque CUDA/cuDNN installée ailleurs sur le PC a été chargée à la place de celle fournie "
        "avec l'application.",
        "Relancez l'application. Si l'erreur revient, choisissez le matériel « CPU » dans Réglages "
        "et copiez le rapport pour le signaler.",
    ),
    (
        "vram",
        re.compile(r"CUDA out of memory|OutOfMemoryError|CUBLAS_STATUS_ALLOC_FAILED|out of memory|"
                   r"failed to allocate", re.I),
        "Mémoire de la carte graphique saturée",
        "La carte graphique n'a plus assez de mémoire (VRAM) pour ce modèle. Un autre logiciel (jeu, "
        "navigateur, montage vidéo) en utilise peut-être une partie.",
        "Fermez les logiciels qui utilisent la carte graphique puis relancez. Sinon, choisissez un modèle "
        "plus léger ou le moteur faster-whisper (int8) dans Réglages.",
    ),
    (
        "cuda",
        re.compile(r"CUDA error|no CUDA GPUs|CUDA driver|cuda runtime|NVIDIA driver|torch\.cuda", re.I),
        "Carte graphique indisponible",
        "Le pilote NVIDIA n'a pas répondu ou la carte graphique n'est pas accessible.",
        "Mettez à jour le pilote NVIDIA puis redémarrez le PC. En attendant, choisissez « CPU » dans Réglages "
        "(beaucoup plus lent).",
    ),
    (
        "ffmpeg",
        re.compile(r"ffmpeg.*(not found|introuvable|No such file)|FileNotFoundError.*ffmpeg|"
                   r"ffprobe.*(not found|introuvable)|\[WinError 2\].*ff(mpeg|probe)", re.I),
        "FFmpeg introuvable",
        "FFmpeg, l'outil qui lit les fichiers audio et vidéo, n'est pas installé ou pas trouvé.",
        "Réinstallez l'application (FFmpeg est fourni) ou installez FFmpeg et ajoutez-le au PATH.",
    ),
    (
        "unreadable",
        re.compile(r"Invalid data found|could not find codec|moov atom not found|"
                   r"Error opening input|does not contain any stream|decod\w* (failed|error)|"
                   r"aucune piste audio|no audio stream", re.I),
        "Fichier illisible",
        "Le fichier audio ou vidéo est endommagé, incomplet ou dans un format non pris en charge.",
        "Ouvrez le fichier dans un lecteur pour vérifier qu'il se lit en entier, ou convertissez-le en MP3/WAV.",
    ),
    (
        "model",
        re.compile(r"model.*(not found|missing|absent|introuvable)|modèle.*(introuvable|absent|requis)|"
                   r"LocalEntryNotFoundError|pyannote.*(token|gated|401|403)|Repository Not Found", re.I),
        "Modèle manquant",
        "Le modèle de transcription ou de séparation des voix n'est pas présent sur ce PC.",
        "Ouvrez Réglages pour installer le modèle, ou choisissez un modèle déjà téléchargé.",
    ),
    (
        "missing-file",
        re.compile(r"No such file or directory|FileNotFoundError|introuvable|cannot find the (file|path)|"
                   r"\[WinError 3\]|\[Errno 2\]", re.I),
        "Fichier introuvable",
        "Le fichier a été déplacé, renommé ou se trouve sur un disque qui n'est plus branché.",
        "Rebranchez le disque ou ajoutez de nouveau le fichier à la file.",
    ),
    (
        "disk",
        re.compile(r"No space left|ENOSPC|WinError 112|disk full|espace disque", re.I),
        "Disque plein",
        "Il n'y a plus assez de place sur le disque pour écrire les fichiers temporaires ou les exports.",
        "Libérez de l'espace ou choisissez un autre dossier de sortie dans Réglages.",
    ),
    (
        "permission",
        re.compile(r"Permission denied|PermissionError|Access is denied|Accès refusé|WinError 5|WinError 32", re.I),
        "Accès refusé",
        "L'application n'a pas pu écrire ou lire un fichier : il est peut-être ouvert dans un autre logiciel "
        "(Word, lecteur) ou le dossier est protégé.",
        "Fermez le fichier dans les autres logiciels, ou choisissez un dossier de sortie dans vos Documents.",
    ),
    (
        "worker",
        re.compile(r"worker (is not running|did not start|stopped)|BrokenPipe|EOFError|processus.*arrêté", re.I),
        "Moteur de traitement arrêté",
        "Le processus de transcription s'est arrêté de façon inattendue.",
        "Relancez le fichier. Si cela se reproduit, redémarrez l'application et copiez le rapport.",
    ),
)


def explain_error(error: str, technical: str = "") -> ErrorExplanation:
    """Explication lisible d'une erreur ; ``technical`` (traceback) est conservé tel quel."""

    text = str(error or "").strip()
    haystack = f"{text}\n{technical or ''}"
    details = "\n\n".join(part for part in (text, (technical or "").strip()) if part)
    for code, pattern, title, message, action in _RULES:
        if pattern.search(haystack):
            return ErrorExplanation(code, title, message, action, details)
    return ErrorExplanation(
        "unknown",
        "Le traitement a échoué",
        text.splitlines()[0][:300] if text else "Une erreur inattendue s'est produite.",
        "Relancez le fichier. Si l'erreur persiste, copiez les détails techniques pour la signaler.",
        details,
    )


__all__ = ["ErrorExplanation", "explain_error"]
