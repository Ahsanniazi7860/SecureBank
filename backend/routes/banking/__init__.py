"""Customer banking pages and APIs (all simulated). Endpoints are all named banking.*"""
from . import accounts, analytics, cards, notifications, payments, profile, support, transactions, transfers  # noqa: F401  (register routes)
from .common import bp  # noqa: F401
