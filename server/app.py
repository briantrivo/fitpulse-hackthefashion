"""Local & Cloud HTTP Server for FitPulse AI (keeps CLOTHSY_API_KEY server-side)."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
from server.clothsy_client import ClothsyServerClient, ConsentRequiredError, TryOnRequest
from server.fit_engine import evaluate_fit_confidence

WEB_DIR = Path(__file__).resolve().parent.parent / "web"
CLIENT = ClothsyServerClient()


class FitPulseHandler(BaseHTTPRequestHandler):
    def _send_json(self, code: int, body: dict) -> None:
        raw = json.dumps(body).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self) -> None:
        if self.path == "/api/health":
            self._send_json(200, {"ok": True, "clothsy_live_key_configured": CLIENT.has_live_key})
            return
        if self.path in ("/", "/index.html"):
            html = (WEB_DIR / "index.html").read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html)))
            self.end_headers()
            self.wfile.write(html)
            return
        self._send_json(404, {"error": "not found"})

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", "0"))
        data = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
        if self.path == "/api/fit-score":
            try:
                res = evaluate_fit_confidence(
                    chest_cm=float(data.get("chest_cm", 96)),
                    waist_cm=float(data.get("waist_cm", 80)),
                    shoulder_cm=float(data.get("shoulder_cm", 44)),
                    fit_style=str(data.get("fit_style", "regular")),
                )
                self._send_json(200, res)
            except ValueError as e:
                self._send_json(400, {"error": str(e)})
            return

        if self.path == "/api/tryon":
            try:
                req = TryOnRequest(
                    person_image_url=str(data.get("person_image_url", "")),
                    garment_image_url=str(data.get("garment_image_url", "")),
                    garment_category=str(data.get("garment_category", "upper_body")),
                    adult_consent_confirmed=bool(data.get("adult_consent_confirmed", False)),
                    label_ai_generated=True,
                )
                self._send_json(200, CLIENT.submit_tryon(req))
            except ConsentRequiredError as e:
                self._send_json(403, {"error": str(e)})
            except (ValueError, RuntimeError) as e:
                self._send_json(400, {"error": str(e)})
            return

        self._send_json(404, {"error": "unknown route"})


def main() -> None:
    port = int(os.environ.get("PORT", "8765"))
    srv = ThreadingHTTPServer(("127.0.0.1", port), FitPulseHandler)
    print(f"FitPulse AI listening on http://127.0.0.1:{port} (live_key={CLIENT.has_live_key})")
    srv.serve_forever()


if __name__ == "__main__":
    main()
