"""Módulos da aplicação."""
from flask import Blueprint

bp = Blueprint("core", __name__)

from core import routes  # noqa: E402,F401  (registra as rotas no blueprint)
