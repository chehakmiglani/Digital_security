import os
import json
import hashlib
from typing import Dict, Any


def package_evidence(incident: Dict[str, Any], lookups: Dict[str, Any]) -> Dict[str, str]:
    """Create an evidence pack for an incident and return a local URI and hash.

    For now this writes a JSON file under ./evidence/<incident_id>.json as a stub
    for S3 uploads. Returns a dict with keys: uri, hash.
    """
    os.makedirs("evidence", exist_ok=True)
    incident_id = incident.get("id")
    path = os.path.join("evidence", f"{incident_id}.json")
    payload = {
        "incident": incident,
        "lookups": lookups,
    }
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)

    # compute sha256
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(8192)
            if not chunk:
                break
            h.update(chunk)

    return {"uri": f"file://{os.path.abspath(path)}", "hash": h.hexdigest()}
