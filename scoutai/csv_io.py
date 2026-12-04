"""CSV import/export.

Export writes one row per startup with a stable ``id`` (the record uid) and every
profile column, plus founders and collections as readable text. Import accepts
that format back, and common header variants from spreadsheets
(e.g. "Company", "Company Name", "URL", "Country").
"""
from __future__ import annotations

import csv
import io
import re

from . import pipeline, repo
from .db import STARTUP_COLUMNS

EXPORT_COLUMNS = ["id"] + [c for c in STARTUP_COLUMNS if c not in {"uid"}] + ["founders", "collections"]

HEADER_ALIASES = {
    "id": "uid", "uid": "uid", "record id": "uid",
    "name": "name", "company": "name", "company name": "name", "startup": "name", "startup name": "name",
    "website": "website", "url": "website", "web": "website", "domain": "website", "homepage": "website",
    "one liner": "one_liner", "one-liner": "one_liner", "tagline": "one_liner", "summary": "one_liner",
    "description": "description", "about": "description",
    "sector": "sector", "industry": "sector", "category": "sector", "vertical": "sector",
    "geography": "geography", "country": "geography", "region": "geography", "location": "geography",
    "hq": "hq_city", "city": "hq_city", "hq city": "hq_city",
    "stage": "stage", "funding stage": "stage", "round": "stage",
    "business model": "business_model", "model": "business_model",
    "founded": "founded_year", "founded year": "founded_year", "year founded": "founded_year",
    "product": "product", "target customers": "target_customers", "customers segment": "target_customers",
    "traction": "traction", "funding history": "funding_history", "funding": "funding_history",
    "total raised": "total_raised", "raised": "total_raised", "total funding": "total_raised",
    "last round": "last_round", "revenue": "revenue", "arr": "revenue", "customers": "customers",
    "employees": "employees", "headcount": "employees", "team size": "employees",
    "why now": "why_now", "linkedin": "linkedin_url", "linkedin url": "linkedin_url",
    "notes": "notes", "note": "notes", "comments": "notes", "tags": "tags", "labels": "tags",
    "status": "status", "pipeline status": "status", "next action": "next_action", "next step": "next_action",
    "due": "next_action_due", "next action due": "next_action_due", "due date": "next_action_due",
    "last verified": "last_verified_at", "last verified at": "last_verified_at",
    "founders": "founders", "founder": "founders", "collections": "collections",
}


def _key(header: str) -> str:
    return re.sub(r"[\s_]+", " ", (header or "").strip().lower())


def map_headers(headers: list[str]) -> dict[str, str]:
    """Map CSV headers to internal fields. Unrecognized headers are reported, not dropped silently."""
    mapping = {}
    for h in headers:
        target = HEADER_ALIASES.get(_key(h)) or (h if h in STARTUP_COLUMNS else None)
        if target and target not in mapping.values():
            mapping[h] = target
    return mapping


def export_csv(conn, startup_ids: list[int] | None = None) -> str:
    rows = repo.list_startups(conn)
    if startup_ids is not None:
        wanted = set(startup_ids)
        rows = [r for r in rows if r["id"] in wanted]
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=EXPORT_COLUMNS, extrasaction="ignore")
    w.writeheader()
    for r in sorted(rows, key=lambda r: r["id"]):
        founders = repo.list_founders(conn, r["id"])
        out = {c: r.get(c) for c in EXPORT_COLUMNS if c in r}
        out["id"] = r["uid"]
        out["founders"] = "; ".join(f["name"] + (f" ({f['role']})" if f.get("role") else "") for f in founders)
        out["collections"] = "; ".join(c["name"] for c in repo.collections_for(conn, r["id"]))
        w.writerow(out)
    return buf.getvalue()


def parse_csv(content: bytes | str) -> tuple[list[dict], dict[str, str], list[str]]:
    """Returns (rows mapped to internal fields, header mapping, ignored headers)."""
    if isinstance(content, bytes):
        for enc in ("utf-8-sig", "cp1254", "latin-1"):
            try:
                content = content.decode(enc)
                break
            except UnicodeDecodeError:
                continue
    sample = content[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    reader = csv.DictReader(io.StringIO(content), dialect=dialect)
    headers = reader.fieldnames or []
    mapping = map_headers(headers)
    ignored = [h for h in headers if h not in mapping]
    rows = []
    for raw in reader:
        row = {mapping[h]: repo.clean(v) for h, v in raw.items() if h in mapping}
        if any(row.values()):
            rows.append(row)
    return rows, mapping, ignored


def plan_import(conn, rows: list[dict]) -> list[dict]:
    """Classify each row: 'new', 'match' (same id/website/name) or 'possible' (similar name),
    with a suggested action the user can change before applying."""
    plan = []
    seen_in_file: dict[str, int] = {}
    for i, row in enumerate(rows):
        if not row.get("name"):
            plan.append({"row": i, "data": row, "kind": "invalid", "action": "skip", "match": None,
                         "reason": "Missing company name"})
            continue
        norm = repo.normalize_name(row["name"])
        if norm in seen_in_file:
            plan.append({"row": i, "data": row, "kind": "invalid", "action": "skip", "match": None,
                         "reason": f"Duplicate of row {seen_in_file[norm] + 1} in this file"})
            continue
        seen_in_file[norm] = i
        d = repo.find_duplicates(conn, row["name"], row.get("website"), uid=row.get("uid"))
        if d["exact"]:
            m = d["exact"][0]
            plan.append({"row": i, "data": row, "kind": "match", "action": "fill_empty", "match": m,
                         "reason": m["reason"]})
        elif d["possible"]:
            m = d["possible"][0]
            plan.append({"row": i, "data": row, "kind": "possible", "action": "skip", "match": m,
                         "reason": f"Similar to existing “{m['name']}” – review"})
        else:
            plan.append({"row": i, "data": row, "kind": "new", "action": "create", "match": None, "reason": ""})
    return plan


IMPORT_ACTIONS = {"create": "Create new", "fill_empty": "Fill empty fields only", "overwrite": "Overwrite fields",
                  "skip": "Skip"}


def apply_import(conn, plan: list[dict]) -> dict:
    stats = {"created": 0, "updated": 0, "skipped": 0}
    for item in plan:
        data, action = dict(item["data"]), item["action"]
        founders_text = data.pop("founders", None)
        collections_text = data.pop("collections", None)
        data.pop("uid", None)
        if data.get("status"):
            data["status"] = pipeline.normalize_status(data["status"])
        if action == "skip":
            stats["skipped"] += 1
            continue
        if action == "create" or item.get("match") is None:
            sid = repo.create_startup(conn, data, origin="import")
            stats["created"] += 1
        else:
            sid = item["match"]["id"]
            current = repo.get_startup(conn, sid)
            status = data.pop("status", None)
            if action == "fill_empty":
                data = {k: v for k, v in data.items() if v and not repo.clean(current.get(k))}
            else:
                data = {k: v for k, v in data.items() if v}
            # Imported values are unverified; never replace a value the user verified.
            meta = repo.field_meta(conn, sid)
            data = {k: v for k, v in data.items() if not (meta.get(k, {}).get("verified") and current.get(k))}
            changed = repo.update_startup(conn, sid, data, origin="import", claim_type=None, verified=False)
            if status and status in pipeline.STATUSES and status != current["status"] and action == "overwrite":
                pipeline.set_status(conn, sid, status, "From CSV import")
                changed.append("status")
            stats["updated" if changed else "skipped"] += 1
        if founders_text:
            existing = {repo.normalize_name(f["name"]) for f in repo.list_founders(conn, sid)}
            for part in re.split(r"[;\n]", founders_text):
                m = re.match(r"\s*([^()]+?)\s*(?:\(([^)]*)\))?\s*$", part)
                if m and m.group(1) and repo.normalize_name(m.group(1)) not in existing:
                    repo.add_founder(conn, sid, m.group(1), m.group(2), claim_type=None)
        if collections_text:
            names = {c["name"].lower(): c["id"] for c in repo.list_collections(conn)}
            for name in [n.strip() for n in collections_text.split(";") if n.strip()]:
                cid = names.get(name.lower()) or repo.create_collection(conn, name)
                names[name.lower()] = cid
                repo.add_to_collection(conn, cid, [sid])
    return stats
