#!/bin/zsh
# Lanceur macOS pour Transcript V10.2.4.
# Depuis le Finder : clic droit > Ouvrir (au premier lancement), puis confirmer.

set -u

PROJECT_DIR="${0:A:h}"
cd "$PROJECT_DIR" || exit 1

if [[ -x ".venv/bin/python" ]]; then
  PYTHON_EXE=".venv/bin/python"
elif command -v python3 >/dev/null 2>&1; then
  PYTHON_EXE="$(command -v python3)"
else
  echo "Python 3 est introuvable."
  echo "Installez Python 3.10 ou plus récent, puis créez l'environnement :"
  echo "  python3 -m venv .venv"
  echo "  source .venv/bin/activate"
  echo "  pip install -e '.[whisper,transformers]'"
  read -r "?Appuyez sur Entrée pour fermer..."
  exit 1
fi

export PYTHONPATH="$PROJECT_DIR/src${PYTHONPATH:+:$PYTHONPATH}"

echo "Lancement de Transcript V10.2.4..."
"$PYTHON_EXE" run_v10.py
EXIT_CODE=$?

if [[ $EXIT_CODE -ne 0 ]]; then
  echo
  echo "Transcript V10 s'est arrêté avec une erreur (code $EXIT_CODE)."
  echo "Consultez le message ci-dessus pour le diagnostic."
  read -r "?Appuyez sur Entrée pour fermer..."
fi

exit $EXIT_CODE
