"""Where an uploaded file goes, and under what name.

Two rules, and both matter more than they look.

The name is generated. A filename arrives from whoever uploaded it, which makes
it two things at once: a path traversal waiting to be tried, and personal data -
``Ada Lovelace disciplinary response.pdf`` discloses the existence of a
disciplinary process to anybody who sees a directory listing or a log line. The
original is kept as a display string on the model and is never part of a path.

The directory is under ``MEDIA_ROOT``, which is ``private-media/`` and outside
anything the web server is configured to serve. ``MEDIA_URL`` is set to ``None``
rather than left alone: Django's default is ``/``, which would make
``document.file.url`` return ``/documents/<person>/<uuid>.pdf`` - an address that
serves nothing today and looks exactly like one that ought to. With ``None`` it
raises instead, so no code can casually hand out a link and no future URLconf is
invited to make one work. Documents reach people through a view that checks who is
asking - Step 3.4 - and by no other route.
"""

import uuid
from pathlib import Path

#: Everything lives under this, relative to MEDIA_ROOT.
ROOT = "documents"


def upload_to(instance, filename: str) -> str:
    """A generated path. The uploader's filename is used for nothing but its suffix.

    Sharded by person so a directory never grows to the size of the whole
    organisation, and because a stray file is then at least attributable.
    """
    suffix = Path(filename).suffix.lower()[:10]
    return f"{ROOT}/{instance.person_id}/{uuid.uuid4()}{suffix}"
