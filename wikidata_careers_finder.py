import argparse
import csv
import os
import time
from dataclasses import dataclass
from typing import Iterable, Optional
from urllib.parse import urljoin

import requests


WIKIDATA_API = "https://www.wikidata.org/w/api.php"


@dataclass(frozen=True)
class CompanyResult:
    company_name: str
    wikidata_qid: str
    wikidata_label: str
    official_website: str
    careers_url: str
    notes: str


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Resolve company official websites via Wikidata and guess careers URLs."
    )
    p.add_argument(
        "--in",
        dest="in_path",
        required=True,
        help="Input: companies.txt (one per line) or CSV with company_name column.",
    )
    p.add_argument("--out", required=True, help="Output CSV path.")
    p.add_argument(
        "--sleep",
        type=float,
        default=0.25,
        help="Sleep between Wikidata requests (default: 0.25s).",
    )
    p.add_argument(
        "--resume",
        action="store_true",
        help="If output exists, skip company_names already written there.",
    )
    p.add_argument(
        "--timeout",
        type=float,
        default=20,
        help="HTTP timeout seconds (default: 20).",
    )
    return p


def _read_company_names(path: str) -> list[str]:
    if path.lower().endswith(".csv"):
        with open(path, "r", encoding="utf-8", newline="") as f:
            reader = csv.DictReader(f)
            if not reader.fieldnames or "company_name" not in reader.fieldnames:
                raise SystemExit("CSV input must have a 'company_name' column.")
            names = []
            for row in reader:
                name = (row.get("company_name") or "").strip()
                if name:
                    names.append(name)
            return names
    else:
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            return [ln.strip() for ln in f.read().splitlines() if ln.strip()]


def _load_done_names(out_path: str) -> set[str]:
    if not os.path.exists(out_path):
        return set()
    try:
        with open(out_path, "r", encoding="utf-8", newline="") as f:
            reader = csv.DictReader(f)
            done = set()
            for row in reader:
                nm = (row.get("company_name") or "").strip()
                if nm:
                    done.add(nm.casefold())
            return done
    except Exception:
        return set()


def _wikidata_search(session: requests.Session, name: str, timeout: float) -> Optional[dict]:
    params = {
        "action": "wbsearchentities",
        "format": "json",
        "language": "en",
        "uselang": "en",
        "search": name,
        "limit": 5,
    }
    r = session.get(WIKIDATA_API, params=params, timeout=timeout)
    r.raise_for_status()
    data = r.json()
    results = data.get("search") or []
    if not results:
        return None
    return results[0]


def _wikidata_official_website(
    session: requests.Session, qid: str, timeout: float
) -> str:
    # P856 = official website
    params = {
        "action": "wbgetentities",
        "format": "json",
        "ids": qid,
        "props": "claims|labels",
        "languages": "en",
    }
    r = session.get(WIKIDATA_API, params=params, timeout=timeout)
    r.raise_for_status()
    data = r.json()
    ent = (data.get("entities") or {}).get(qid) or {}
    claims = ent.get("claims") or {}
    p856 = claims.get("P856") or []
    for claim in p856:
        mainsnak = claim.get("mainsnak") or {}
        datavalue = mainsnak.get("datavalue") or {}
        value = datavalue.get("value")
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _probe_url(
    session: requests.Session, url: str, timeout: float
) -> bool:
    try:
        # HEAD first (fast), fallback to GET
        h = session.head(url, allow_redirects=True, timeout=timeout)
        if 200 <= h.status_code < 400:
            return True
        g = session.get(url, allow_redirects=True, timeout=timeout)
        return 200 <= g.status_code < 400
    except Exception:
        return False


def _guess_careers_url(
    session: requests.Session, website: str, timeout: float
) -> str:
    if not website:
        return ""
    base = website.strip()
    if not (base.startswith("http://") or base.startswith("https://")):
        base = "https://" + base

    candidates = [
        "careers",
        "career",
        "jobs",
        "job",
        "join-us",
        "work-with-us",
        "about/careers",
        "company/careers",
        "careers/",
        "jobs/",
    ]
    for path in candidates:
        u = urljoin(base.rstrip("/") + "/", path)
        if _probe_url(session, u, timeout=timeout):
            return u
    return ""


def _write_header_if_needed(out_path: str) -> None:
    if os.path.exists(out_path) and os.path.getsize(out_path) > 0:
        return
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    with open(out_path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(
            f,
            fieldnames=[
                "company_name",
                "wikidata_qid",
                "wikidata_label",
                "official_website",
                "careers_url",
                "notes",
            ],
        )
        w.writeheader()


def _append_rows(out_path: str, rows: Iterable[CompanyResult]) -> None:
    with open(out_path, "a", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(
            f,
            fieldnames=[
                "company_name",
                "wikidata_qid",
                "wikidata_label",
                "official_website",
                "careers_url",
                "notes",
            ],
        )
        for r in rows:
            w.writerow(
                {
                    "company_name": r.company_name,
                    "wikidata_qid": r.wikidata_qid,
                    "wikidata_label": r.wikidata_label,
                    "official_website": r.official_website,
                    "careers_url": r.careers_url,
                    "notes": r.notes,
                }
            )


def main() -> None:
    args = _build_parser().parse_args()
    names = _read_company_names(args.in_path)
    done = _load_done_names(args.out) if args.resume else set()
    _write_header_if_needed(args.out)

    session = requests.Session()
    session.headers.update(
        {
            "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36"
        }
    )

    batch: list[CompanyResult] = []
    for idx, name in enumerate(names, start=1):
        if name.casefold() in done:
            continue

        qid = ""
        label = ""
        website = ""
        careers = ""
        notes = ""

        try:
            hit = _wikidata_search(session, name, timeout=args.timeout)
            if not hit:
                notes = "no_wikidata_match"
            else:
                qid = (hit.get("id") or "").strip()
                label = (hit.get("label") or "").strip()
                website = _wikidata_official_website(session, qid, timeout=args.timeout)
                if not website:
                    notes = "no_official_website_on_wikidata"
                else:
                    careers = _guess_careers_url(session, website, timeout=args.timeout)
                    if not careers:
                        notes = "no_careers_url_found"
        except Exception as e:
            notes = f"error: {type(e).__name__}"

        batch.append(
            CompanyResult(
                company_name=name,
                wikidata_qid=qid,
                wikidata_label=label,
                official_website=website,
                careers_url=careers,
                notes=notes,
            )
        )

        if len(batch) >= 25:
            _append_rows(args.out, batch)
            batch = []

        if args.sleep > 0:
            time.sleep(args.sleep)

    if batch:
        _append_rows(args.out, batch)

    print(f"Done. Wrote results to {args.out}")


if __name__ == "__main__":
    main()



