"""En liten HTTP-tjener som gir visningene det de trenger.

Den leser bare. Den skriver aldri til loggen, og den har ingen tilstand
utover det den leser fra journalen ved hvert kall. Det er med vilje: en
visning som kan skrive, er en visning som kan finne på noe.
"""

from __future__ import annotations

import json
import mimetypes
import threading
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import journal
from .bus import EventReader, verify
from .clock import SYSTEM_CLOCK
from .derive import summary
from .modules import label_of

UI = Path(__file__).resolve().parents[2] / "ui"


class Handler(BaseHTTPRequestHandler):
    server_version = "quantcore"

    def __init__(self, *a, directory: Path, **kw):
        self.journal_dir = directory
        super().__init__(*a, **kw)

    # -- ruter -------------------------------------------------------------

    def do_GET(self) -> None:  # noqa: N802
        u = urlparse(self.path)
        q = parse_qs(u.query)
        try:
            if u.path == "/api/summary":
                self._json(self._summary())
            elif u.path == "/api/events":
                since = int(q.get("since", ["0"])[0])
                self._json(self._events(since))
            elif u.path == "/api/verify":
                r = verify(self.journal_dir)
                self._json(
                    {
                        "ok": r.ok,
                        "count": r.count,
                        "first_seq": r.first_seq,
                        "last_seq": r.last_seq,
                        "gaps": r.gaps,
                        "unreadable": r.unreadable,
                        "time_reversals": r.time_reversals,
                        "report": r.report(),
                    }
                )
            else:
                self._static(u.path)
        except BrokenPipeError:
            pass
        except Exception as exc:  # noqa: BLE001
            self._json({"error": str(exc)}, status=500)

    # -- svar --------------------------------------------------------------

    def _summary(self) -> dict:
        events = EventReader(self.journal_dir).read_all()
        now = SYSTEM_CLOCK.now_ms()
        data = summary(events, now)
        data["journal"] = journal.read(self.journal_dir)
        data["journal"]["dir"] = str(self.journal_dir)
        return data

    def _events(self, since: int) -> dict:
        """Hendelsene etter ``since``, i løpenummerrekkefølge.

        Stigende, i motsetning til Live activity, fordi den som henter
        inkrementelt skal kunne skjøte resultatet rett på det den har.
        """
        events = [e for e in EventReader(self.journal_dir).read_all() if e.seq > since]
        return {
            "journal": journal.read(self.journal_dir),
            "now": SYSTEM_CLOCK.now_ms(),
            "last_seq": events[-1].seq if events else since,
            "events": [
                {
                    "seq": e.seq,
                    "ts": e.ts,
                    "module": e.module,
                    "label": label_of(e.module),
                    "type": e.type,
                    "key": e.key,
                    "value": e.value,
                }
                for e in events
            ],
        }

    def _json(self, obj: dict, status: int = 200) -> None:
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _static(self, path: str) -> None:
        rel = "live.html" if path in ("/", "") else path.lstrip("/")
        target = (UI / rel).resolve()
        if not str(target).startswith(str(UI.resolve())) or not target.is_file():
            self.send_error(404)
            return
        body = target.read_bytes()
        ctype = mimetypes.guess_type(str(target))[0] or "application/octet-stream"
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a) -> None:  # stille
        pass


def serve(directory: str | Path, port: int = 8731, block: bool = True):
    d = Path(directory)
    srv = ThreadingHTTPServer(("127.0.0.1", port), partial(Handler, directory=d))
    meta = journal.read(d)
    merke = "SYNTETISK" if meta["synthetic"] else "EKTE"
    print(f"quantcore · journal {d} [{merke}]")
    print(f"http://127.0.0.1:{port}/")
    if not block:
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        return srv
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
    return srv
