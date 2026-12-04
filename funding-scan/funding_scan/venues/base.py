from __future__ import annotations

import os
from dataclasses import dataclass, field

from ..http import request_json
from ..model import Book, Quote


@dataclass
class VenueStatus:
    venue: str
    ok: bool
    markets: int = 0
    seconds: float = 0.0
    note: str = ""


class Venue:
    name = "base"
    has_book = True

    def __init__(self, timeout: float = 20):
        self.timeout = timeout

    def get(self, url, body=None, headers=None):
        return request_json(url, body, headers, timeout=self.timeout)

    def snapshot(self) -> list[Quote]:
        raise NotImplementedError

    def book(self, q: Quote) -> Book | None:
        return None

    @staticmethod
    def env(name: str, default: str) -> str:
        return os.environ.get(name) or default
