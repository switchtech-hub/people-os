"""Where a policy file goes.

The same two rules as the document vault, for the same reasons: the name is
generated so that an uploaded filename is never part of a path, and the
directory sits under ``MEDIA_ROOT`` where nothing is served.

Sharded by policy rather than by person, which is the only difference. A policy
is about the Group, not about anybody - and that is also why a policy file is
not a ``Document``: every row in the vault is filed against a person, its
visibility follows that person, and a policy has no person to follow.
"""

import uuid
from pathlib import Path

#: Everything lives under this, relative to MEDIA_ROOT.
ROOT = "policies"


def upload_to(instance, filename: str) -> str:
    suffix = Path(filename).suffix.lower()[:10]
    return f"{ROOT}/{instance.policy_id}/{uuid.uuid4()}{suffix}"


#: Receipts for statutory filings. Sharded by entity, because a filing belongs
#: to the company that made it and to no person at all.
RECEIPTS = "receipts"


def receipt_upload_to(instance, filename: str) -> str:
    suffix = Path(filename).suffix.lower()[:10]
    return f"{RECEIPTS}/{instance.entity_id}/{uuid.uuid4()}{suffix}"
