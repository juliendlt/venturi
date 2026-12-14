"""Extraction HTTP avec la bibliothèque standard : délai maximal et nouvelles tentatives."""

from __future__ import annotations

import logging
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Mapping

from .base import SourceClient, SourceUnavailableError

logger = logging.getLogger("venturi.source.http")


class HttpSourceClient(SourceClient):
    def __init__(self, timeout_seconds: float, retries: int, backoff_seconds: float, user_agent: str):
        self.timeout_seconds = timeout_seconds
        self.retries = retries
        self.backoff_seconds = backoff_seconds
        self.user_agent = user_agent

    def fetch(self, url: str, params: Mapping[str, str], label: str) -> bytes:
        full_url = f"{url}?{urllib.parse.urlencode(params)}" if params else url
        request = urllib.request.Request(full_url, headers={"User-Agent": self.user_agent})
        last_error = ""
        for attempt in range(1, self.retries + 1):
            try:
                with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:
                    content = response.read()
                logger.info("%s : %d octets reçus (tentative %d)", label, len(content), attempt)
                return content
            except urllib.error.HTTPError as error:
                last_error = f"HTTP {error.code} {error.reason}"
                # Une erreur 4xx (requête invalide) ne se corrige pas en réessayant.
                if 400 <= error.code < 500 and error.code != 429:
                    break
            except (urllib.error.URLError, TimeoutError, OSError) as error:
                last_error = str(getattr(error, "reason", error))
            logger.warning("%s : tentative %d/%d en échec (%s)", label, attempt, self.retries, last_error)
            if attempt < self.retries:
                time.sleep(self.backoff_seconds * attempt)
        raise SourceUnavailableError(f"{label} injoignable : {last_error}")
