"""Minimize GitHub Status to public incident identifiers and update times."""
from datetime import datetime, timezone
import json
import re

URL = "https://www.githubstatus.com/api/v2/incidents.json"
STATES = {"investigating", "identified", "monitoring", "resolved"}


def allowed(url):
    return url == URL


def instant(value):
    time = datetime.fromisoformat(value)
    if time.tzinfo is None:
        raise ValueError("An incident timestamp lacks its zone")
    return time.astimezone(timezone.utc)


def utc(value):
    return instant(value).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def collect(get):
    feed = json.loads(get(URL))
    if feed["page"]["id"] != "kctbh9vrtdwd":
        raise ValueError("Unexpected status page")
    rows = []
    for incident in feed["incidents"]:
        updates = []
        for event in incident["incident_updates"]:
            if event["status"] == "postmortem":
                continue
            displayed, created = utc(event["display_at"]), utc(event["created_at"])
            item = dict(at=displayed, state=event["status"])
            if created != displayed:
                item["created"] = created
            updates.append(item)
        updates.sort(key=lambda u: (u["at"], u["state"] == "resolved"))
        # The API may label an already closed incident "postmortem". The last
        # operational post must still be a real resolution, checked in validate().
        state = incident["status"]
        if state == "postmortem":
            state = "resolved"
        rows.append(dict(key=incident["id"], created=utc(incident["created_at"]),
                         state=state, impact=incident["impact"], updates=updates))
    return sorted(rows, key=lambda row: (row["created"], row["key"]))


def validate(rows, stamp, urls):
    if urls != [URL] or len(rows) != 50 or len({r["key"] for r in rows}) != len(rows):
        raise ValueError("Expected a complete window of 50 distinct public incidents")
    for row in rows:
        if (set(row) != {"key", "created", "state", "impact", "updates"}
                or not re.fullmatch("[a-z0-9]{12}", row["key"])
                or row["state"] not in STATES or instant(row["created"]).date() > stamp
                or utc(row["created"]) != row["created"]
                or row["impact"] not in {"none", "minor", "major", "critical"}):
            raise ValueError("Unexpected incident metadata")
        updates = row["updates"]
        if row["state"] == "resolved" and (not updates or updates[-1]["state"] != "resolved"):
            raise ValueError("Resolved incident lacks a final resolution update")
        for event in updates:
            if (set(event) - {"at", "state", "created"} or event["state"] not in STATES
                    or utc(event["at"]) != event["at"]
                    or ("created" in event and utc(event["created"]) != event["created"])
                    or instant(event["at"]).date() > stamp
                    or instant(event.get("created", event["at"])).date() > stamp):
                raise ValueError("Unexpected public update")
        if [u["at"] for u in updates] != sorted(u["at"] for u in updates):
            raise ValueError("Public update times are out of order")


def check_progress(old, new):
    if max(r["created"] for r in new) < max(r["created"] for r in old):
        raise ValueError("Incident feed went backwards")
