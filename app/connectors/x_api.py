"""X (Twitter) API v2 connector iskeleti. Ücretli API anahtarı gerekir; varsayılan kapalı."""
from __future__ import annotations

import os

from ..article import Article
from ..http import FetchError
from ..timeutil import parse_datetime
from .base import Connector

API = "https://api.x.com/2"


class XApiConnector(Connector):
    type_name = "x_api"

    def fetch(self) -> list[Article]:
        token = os.getenv(self.cfg.opt("bearer_token_env", "X_BEARER_TOKEN"), "")
        if not token:
            raise FetchError("X API anahtarı tanımlı değil (bearer_token_env)")
        username = self.cfg.require("username")
        headers = {"Authorization": f"Bearer {token}"}
        # Resmî API: robots.txt kontrolü gerekmez
        user = self.client.get(f"{API}/users/by/username/{username}", headers=headers, check_robots=False)
        user_id = user.json()["data"]["id"]
        resp = self.client.get(
            f"{API}/users/{user_id}/tweets",
            params={"max_results": 50, "tweet.fields": "created_at", "exclude": "retweets,replies"},
            headers=headers,
            check_robots=False,
        )
        return self.parse(resp.json(), username)

    def parse(self, payload: dict, username: str) -> list[Article]:
        out = []
        for tweet in payload.get("data", []):
            text = tweet.get("text", "")
            out.append(
                self.article(
                    url=f"https://x.com/{username}/status/{tweet['id']}",
                    title=text[:200],
                    published_at=parse_datetime(tweet.get("created_at")),
                )
            )
        return out
