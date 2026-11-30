"""The talent page's data (docs/plan-step4-talent-page.md): one talent = all their linked channels.

resolve(groups, key)      - {main, keys} for any of a talent's keys (an unlinked key is its own talent).
merge_profiles(profiles)  - one profile from several channels' profiles, field by field (the main
                            channel's first; facts missing there come from the others - a birthday may only
                            be on a secondary channel).
history_for(entries, keys, now, days, cap) - past streams of those keys (newest first, capped) and when
                            they last streamed.
Pure functions; shell/talentdata.py talent_page() gathers the inputs (talents, profiles, history, graduation, accounts).
"""

SCALARS = ("name", "name_native", "catch", "intro", "image", "birthday", "debut", "official", "wiki")


def resolve(groups, key):
    """groups: {main: [keys]} (core/sources/talents.py) -> {"main", "keys"} with the requested key included."""
    mapping = {k: main for main, ks in (groups or {}).items() for k in ks}
    main = mapping.get(key, key)
    keys = list((groups or {}).get(main) or [main])
    if main not in keys:
        keys.insert(0, main)
    if key not in keys:
        keys.append(key)
    return {"main": main, "keys": keys}


def merge_profiles(profiles):
    """[(key, profile or None)] in priority order -> (merged profile or None, [keys that had one])."""
    have = [(k, p) for k, p in profiles if isinstance(p, dict)]
    if not have:
        return None, []
    out = dict(have[0][1])
    for _k, p in have[1:]:
        for f in SCALARS:
            if not out.get(f) and p.get(f):
                out[f] = p[f]
        labels = {(x.get("label") or "").lower() for x in out.get("fields") or [] if isinstance(x, dict)}
        out["fields"] = list(out.get("fields") or []) + [x for x in p.get("fields") or []
                                                         if isinstance(x, dict) and (x.get("label") or "").lower() not in labels]
        tags = {(h.get("tag") if isinstance(h, dict) else str(h)).lower() for h in out.get("hashtags") or []}
        out["hashtags"] = list(out.get("hashtags") or []) + [h for h in p.get("hashtags") or []
                                                             if (h.get("tag") if isinstance(h, dict) else str(h)).lower() not in tags]
        urls = {(l.get("url") or "").rstrip("/").lower() for l in out.get("links") or [] if isinstance(l, dict)}
        out["links"] = list(out.get("links") or []) + [l for l in p.get("links") or []
                                                       if isinstance(l, dict) and (l.get("url") or "").rstrip("/").lower() not in urls]
    return out, [k for k, _p in have]


def history_for(entries, keys, now, days=60, cap=150):
    """entries: history.range() output (one read for all keys) -> (past streams newest first, last streamed time)."""
    keys = set(keys)
    mine = [e for e in entries or [] if e.get("channel_key") in keys]
    last = max((e.get("ended_at") or e.get("last_seen") or e.get("started_at") or 0 for e in mine), default=0) or None
    cut = now - days * 86400
    recent = [dict(e, status="ended") for e in mine if (e.get("ended_at") or e.get("last_seen") or e.get("started_at") or 0) >= cut]
    recent.sort(key=lambda e: e.get("started_at") or 0, reverse=True)
    return recent[:cap], last


def collab_partners(entries, keys, own_ids, followed, top=10):
    """Who the talent streamed with most (history entries' "collab": [[channel id, name, photo]]) ->
    [{id, name, photo, count, key (when you follow them)}], most first."""
    keys = set(keys)
    seen = {}
    for e in entries or []:
        if e.get("channel_key") not in keys:
            continue
        for m in e.get("collab") or []:
            if not isinstance(m, (list, tuple)) or not m or m[0] in own_ids:
                continue
            p = seen.setdefault(m[0], {"id": m[0], "name": "", "photo": "", "count": 0, "key": followed.get(m[0])})
            p["count"] += 1
            p["name"] = p["name"] or (m[1] if len(m) > 1 else "")
            p["photo"] = p["photo"] or (m[2] if len(m) > 2 else "")
    return sorted(seen.values(), key=lambda p: (-p["count"], p["name"].lower()))[:top]
