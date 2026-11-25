"""Twitch monitoring through Twitch's public GQL endpoint (the same client id
streamlink itself uses). No login or API key needed. Twitch is monitor-only:
clicking a Twitch stream opens it in the browser (or, optionally, streamlink)."""
import re

import requests

GQL_URL = "https://gql.twitch.tv/gql"
CLIENT_ID = "kimne78kx3ncx6brgo4mv6wki5h1ko"

_FIELDS = """
id login displayName profileImageURL(width: 150) description
stream { id title viewersCount createdAt previewImageURL(width: 640, height: 360) game { displayName } }
"""

_session = requests.Session()
_session.headers.update({"Client-ID": CLIENT_ID, "Content-Type": "application/json",
                         "User-Agent": "Mozilla/5.0"})


def _gql(query, variables=None):
    r = _session.post(GQL_URL, json={"query": query, "variables": variables or {}}, timeout=20)
    r.raise_for_status()
    data = r.json()
    if isinstance(data, dict) and data.get("errors") and not data.get("data"):
        raise RuntimeError(data["errors"][0].get("message", "Twitch GQL error"))
    return data.get("data") or {}


def _user(u):
    if not u:
        return None
    s = u.get("stream")
    return {
        "provider": "twitch",
        "id": u["id"],
        "login": u.get("login") or "",
        "name": u.get("displayName") or u.get("login") or u["id"],
        "avatar": u.get("profileImageURL") or "",
        "description": u.get("description") or "",
        "stream": None if not s else {
            "id": s.get("id"),
            "title": s.get("title") or "",
            "viewers": s.get("viewersCount"),
            "started_at": s.get("createdAt"),
            "thumbnail": s.get("previewImageURL") or "",
            "game": (s.get("game") or {}).get("displayName") or "",
        },
    }


def users_by_id(ids):
    """Look up many users by numeric id, 100 per request."""
    out = []
    ids = [i for i in ids if i]
    for n in range(0, len(ids), 100):
        chunk = ids[n:n + 100]
        data = _gql("query($ids:[ID!]){ users(ids:$ids){ %s } }" % _FIELDS, {"ids": chunk})
        out.extend(x for x in (_user(u) for u in data.get("users") or []) if x)
    return out


def user_by_login(login):
    data = _gql("query($l:String!){ user(login:$l){ %s } }" % _FIELDS, {"l": login})
    return _user(data.get("user"))


def resolve_channel(text):
    """twitch.tv URL / login / 'twitch:login' -> follow entry"""
    t = (text or "").strip()
    m = re.search(r"twitch\.tv/([A-Za-z0-9_]+)", t)
    login = m.group(1) if m else re.sub(r"^twitch:", "", t, flags=re.I).strip().lstrip("@")
    if not re.fullmatch(r"[A-Za-z0-9_]{2,40}", login or ""):
        raise ValueError("Not a valid Twitch channel name")
    u = user_by_login(login.lower())
    if not u:
        raise ValueError(f"Twitch channel '{login}' not found")
    return {"provider": "twitch", "id": u["id"], "name": u["name"], "handle": u["login"], "avatar": u["avatar"]}


def channel_url(login):
    return f"https://www.twitch.tv/{login}"
