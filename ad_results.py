"""Ad results: what the client's Facebook, Google and LinkedIn ads did.

The client's sub-account holds the connection to each ad account. This reads the totals
for a period and puts the three networks on one scale: spend, times shown, clicks and
leads. Nothing is stored; a period is cached for a few minutes because a page load asks
several reports at once.

* Read-only, with the scope ``adPublishing.readonly``.
* Facebook and Google report under two sources (ads built in the sub-account's Ad
  Manager, and a connected ad account). Both are asked and the fuller one is used, so a
  campaign that appears under both is not counted twice.
* Spend is in each ad account's own currency; the API does not say which.
"""

import datetime
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import client_crm

SCOPE = "adPublishing.readonly"
PERIODS = (7, 28, 90)
CACHE_SECONDS = 600
SOURCES = ("INTEGRATION", "AD_MANAGER")
NETWORKS = (("facebook", "Facebook and Instagram"), ("google", "Google"),
            ("linkedin", "LinkedIn"))
_cache = {}
_lock = threading.Lock()


def _number(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _row(spend=0.0, shown=0.0, clicks=0.0, leads=0.0):
    return {"spend": round(spend, 2), "shown": int(shown), "clicks": int(clicks),
            "leads": int(round(leads))}


def _dates(days, today=None):
    today = today or datetime.datetime.now(datetime.timezone.utc).date()
    end = today - datetime.timedelta(days=1)          # the last full day
    start = end - datetime.timedelta(days=days - 1)
    return start.isoformat(), end.isoformat()


def _facebook(org_id, start, end, source):
    body = client_crm.api("GET", "/ad-publishing/facebook/reporting", org_id, query={
        "locationId": client_crm.location(org_id), "startDate": start, "endDate": end,
        "fields": "impressions,clicks,spend,conversions", "type": source}, needs=SCOPE)
    totals = body.get("totals") or {}
    return _row(_number(totals.get("spend")), _number(totals.get("impressions")),
                _number(totals.get("clicks")), _number(totals.get("conversions")))


def _google(org_id, start, end, source):
    body = client_crm.api("GET", "/ad-publishing/google/reporting", org_id, query={
        "locationId": client_crm.location(org_id), "startDate": start, "endDate": end,
        "fields": "impressions,clicks,cost_micros,conversions", "type": source},
        needs=SCOPE)
    totals = body.get("totals") or {}
    return _row(_number(totals.get("costMicros")) / 1000000.0,
                _number(totals.get("impressions")), _number(totals.get("clicks")),
                _number(totals.get("conversions")))


def _linkedin(org_id, start, end, _source=None):
    body = client_crm.api("GET", "/ad-publishing/linkedin/reporting", org_id, query={
        "locationId": client_crm.location(org_id), "startDate": start, "endDate": end,
        "groupBy": "month",
        "fields": "impressions,clicks,costInLocalCurrency,oneClickLeads,"
                  "externalWebsitePostClickConversions"}, needs=SCOPE)
    totals = body.get("totals") or {}
    return _row(_number(totals.get("costInLocalCurrency")),
                _number(totals.get("impressions")), _number(totals.get("clicks")),
                _number(totals.get("oneClickLeads"))
                + _number(totals.get("externalWebsitePostClickConversions")))


_READERS = {"facebook": (_facebook, SOURCES), "google": (_google, SOURCES),
            "linkedin": (_linkedin, (None,))}


def _network(org_id, network, start, end):
    """The fuller of a network's sources, or the error when none answered."""
    reader, sources = _READERS[network]
    best, errors = None, []
    for source in sources:
        try:
            row = reader(org_id, start, end, source)
        except client_crm.CrmError as exc:
            errors.append(str(exc))
            continue
        if best is None or (row["shown"], row["spend"]) > (best["shown"], best["spend"]):
            best = row
    if best is None:
        return None, errors[0] if errors else ""
    return best, ""


def _finish(row):
    row = dict(row)
    row["cost_per_click"] = round(row["spend"] / row["clicks"], 2) if row["clicks"] else None
    row["cost_per_lead"] = round(row["spend"] / row["leads"], 2) if row["leads"] else None
    row["click_rate"] = (round(100.0 * row["clicks"] / row["shown"], 2)
                         if row["shown"] else None)
    return row


def forget(org_id=None):
    with _lock:
        if org_id is None:
            _cache.clear()
        else:
            for key in [key for key in _cache if key[0] == org_id]:
                _cache.pop(key, None)


def results(org_id, days=28):
    """``{days, start, end, networks: [...], total, errors}`` for one period."""
    days = days if days in PERIODS else 28
    if not client_crm.ready(org_id):
        raise client_crm.CrmError(client_crm.NOT_CONNECTED)
    start, end = _dates(days)
    key = (org_id, days, start)
    with _lock:
        hit = _cache.get(key)
    if hit and hit[0] > time.time():
        return hit[1]
    with ThreadPoolExecutor(max_workers=len(NETWORKS)) as pool:
        found = list(pool.map(lambda item: _network(org_id, item[0], start, end), NETWORKS))
    networks, errors = [], []
    total = _row()
    for (network, label), (row, error) in zip(NETWORKS, found):
        if row is None:
            errors.append("%s: %s" % (label, error))
            continue
        if not (row["shown"] or row["spend"] or row["clicks"]):
            continue                    # connected or not, nothing ran in this period
        for field in ("spend", "shown", "clicks", "leads"):
            total[field] += row[field]
        networks.append(dict(_finish(row), id=network, label=label))
    total["spend"] = round(total["spend"], 2)
    out = {"days": days, "start": start, "end": end, "networks": networks,
           "total": _finish(total), "errors": errors,
           # Every network refused: the scope is missing or nothing is connected.
           "unavailable": len(errors) == len(NETWORKS)}
    with _lock:
        _cache[key] = (time.time() + CACHE_SECONDS, out)
    return out


def check(org_id):
    """One line for the agency's Test connection button."""
    forget(org_id)
    try:
        found = results(org_id, 28)
    except client_crm.CrmError as exc:
        return {"ok": False, "output": "Ad results will not show yet. %s" % exc}
    if found["unavailable"]:
        return {"ok": False, "output": "Ad results will not show yet. %s"
                % found["errors"][0]}
    if not found["networks"]:
        return {"ok": True, "output": "Ad results: no ads ran in the last 28 days."}
    return {"ok": True, "output": "Ad results: reading %s."
            % ", ".join(item["label"] for item in found["networks"])}
