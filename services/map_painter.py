# Copyright (c) 2026 f4rsantos. All rights reserved.
# Unauthorized copying, modification, or distribution of this file,
# via any medium, is strictly prohibited without explicit written
# permission from the copyright holder. Contact: f4rsantos@gmail.com

import asyncio
import base64
import json
import time
from typing import Optional

import httpx
import jwt

from services.map_overlay_service import FIREBASE_DOC_ROOT, FIREBASE_PROJECT_ID, _firestore_unwrap
from utils.nation_names import is_former_name

TOKEN_URL = "https://oauth2.googleapis.com/token"
SCOPE = "https://www.googleapis.com/auth/datastore"
DOCUMENT_URL = (
    f"https://firestore.googleapis.com/v1/projects/{FIREBASE_PROJECT_ID}"
    f"/databases/(default)/documents/mapConfigs/{FIREBASE_DOC_ROOT}"
)
ATTEMPTS = 4
DEFAULT_FILL = "2ecc71"

_service_account: Optional[dict] = None
_token: Optional[str] = None
_token_expires_at = 0.0


class MapMissing(Exception):
    pass


def set_service_account(raw: Optional[str]) -> None:
    global _service_account, _token
    _token = None
    _service_account = None
    if not raw or not raw.strip():
        return
    text = raw.strip()
    try:
        account = json.loads(text if text.startswith("{") else base64.b64decode(text))
        _service_account = {"client_email": account["client_email"], "private_key": account["private_key"]}
    except (ValueError, KeyError, TypeError):
        raise ValueError("The map service account is not valid JSON or base64 of it.") from None


def is_ready() -> bool:
    return _service_account is not None


async def _access_token(client: httpx.AsyncClient) -> str:
    global _token, _token_expires_at
    if _token and time.time() < _token_expires_at - 60:
        return _token
    now = int(time.time())
    assertion = jwt.encode(
        {"iss": _service_account["client_email"], "scope": SCOPE, "aud": TOKEN_URL, "iat": now, "exp": now + 3600},
        _service_account["private_key"], algorithm="RS256",
    )
    response = await client.post(TOKEN_URL, data={
        "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer", "assertion": assertion,
    })
    response.raise_for_status()
    body = response.json()
    _token = body["access_token"]
    _token_expires_at = time.time() + body.get("expires_in", 3600)
    return _token


def find_map_nation(map_nations: list, names: list[str]) -> Optional[int]:
    known = {name.strip().lower() for name in names if name}
    labelled = [
        (nation["id"], {nation[key].strip().lower() for key in ("name", "abb") if nation.get(key)})
        for nation in map_nations
    ]
    for nation_id, labels in labelled:
        if labels & known:
            return nation_id
    for nation_id, labels in labelled:
        if any(is_former_name(label, name) for label in labels for name in known):
            return nation_id
    return None


def paint_cells(overlay: dict, cells: list, names: list[str], color: Optional[str], from_names: list[str] = ()) -> int:
    width, height = int(overlay.get("width") or 0), int(overlay.get("height") or 0)
    hexes = overlay.get("hexes") or []
    hexes.extend([] for _ in range(width - len(hexes)))
    nations = overlay["factions"] = overlay.get("factions") or []
    holder_id = find_map_nation(nations, from_names) if from_names else None
    if from_names and holder_id is None:
        return 0
    matching = []
    for q, r in cells:
        if not (0 <= q < width and 0 <= r < height):
            continue
        column = hexes[q] = hexes[q] or []
        column.extend([None] * (height - len(column)))
        if column[r] == holder_id:
            matching.append((q, r))
    if not matching:
        return 0
    overlay["hexes"] = hexes
    nation_id = find_map_nation(nations, names) if names else None
    if names and nation_id is None:
        nation_id = max((nation["id"] for nation in nations), default=0) + 1
        nations.append({
            "id": nation_id, "name": names[0], "abb": names[-1], "fill": (color or DEFAULT_FILL).lstrip("#"),
            "stroke": "000000", "hexCount": 0, "hexes": [],
        })
    for q, r in matching:
        hexes[q][r] = nation_id
    return len(matching)


def _read_map(document: dict, world_name: str) -> tuple[str, dict]:
    wanted = world_name.strip().lower()
    for key, value in document.get("fields", {}).items():
        if key.lower() != wanted:
            continue
        stored = _firestore_unwrap(value)
        overlay = stored.get("overlay") if isinstance(stored, dict) else None
        overlay = json.loads(overlay) if isinstance(overlay, str) else overlay
        if isinstance(overlay, dict) and overlay.get("width") and overlay.get("height"):
            return key, overlay
    raise MapMissing(f"{world_name} has no map to paint")


def _is_outdated(response: httpx.Response) -> bool:
    if response.status_code in (409, 412):
        return True
    return response.status_code == 400 and "FAILED_PRECONDITION" in response.text


async def paint(world_name: str, cells: list, names: list[str], color: Optional[str], from_names: list[str] = ()) -> int:
    async with httpx.AsyncClient(timeout=30) as client:
        for attempt in range(ATTEMPTS):
            headers = {"Authorization": f"Bearer {await _access_token(client)}"}
            response = await client.get(DOCUMENT_URL, headers=headers)
            response.raise_for_status()
            document = response.json()
            key, overlay = _read_map(document, world_name)
            painted = paint_cells(overlay.get("overlay") or overlay, cells, names, color, from_names)
            if not painted:
                return 0
            quoted = key.replace("\\", "\\\\").replace("`", "\\`")
            text = json.dumps(overlay, ensure_ascii=False, separators=(",", ":"))
            response = await client.patch(
                DOCUMENT_URL, headers=headers,
                params={
                    "updateMask.fieldPaths": f"`{quoted}`.overlay",
                    "currentDocument.updateTime": document["updateTime"],
                },
                json={"fields": {key: {"mapValue": {"fields": {"overlay": {"stringValue": text}}}}}},
            )
            if _is_outdated(response):
                await asyncio.sleep(attempt + 1)
                continue
            response.raise_for_status()
            return painted
    raise RuntimeError(f"The map of {world_name} kept changing while it was painted")
