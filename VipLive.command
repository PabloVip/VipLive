#!/bin/zsh
# Doble clic para abrir VipLive
cd "$(dirname "$0")" && exec .venv/bin/python main.py "$@"
