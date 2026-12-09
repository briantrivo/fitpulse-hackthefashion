"""
Server-side Clothsy AI Virtual Try-On client for FitPulse AI.
Security contract: CLOTHSY_API_KEY is read strictly from server environment variables
and is NEVER embedded in HTML, client-side JavaScript, or committed to Git.
"""

from dataclasses import dataclass
import json
import os
import time
from typing import Any, Callable, Dict, Optional
import urllib.error
import urllib.request

DEFAULT_CLOTHSY_BASE_URL = "https://api.clothsyai.fabricvton.com/api/v1"


class ConsentRequiredError(PermissionError):
    """Raised when adult-consent or AI-disclosure attestation is missing."""


@dataclass
class TryOnRequest:
    person_image_url: str
    garment_image_url: str
    garment_category: str = "upper_body"
    adult_consent_confirmed: bool = False
    label_ai_generated: bool = True

    def validate(self) -> None:
        if not self.adult_consent_confirmed:
            raise ConsentRequiredError("Explicit adult subject consent is required before running try-on")
        if not self.label_ai_generated:
            raise ConsentRequiredError("AI-generated output labeling must remain enabled")
        if not self.person_image_url.startswith(("http://", "https://")):
            raise ValueError("person_image_url must be a valid HTTP(S) URL")
        if not self.garment_image_url.startswith(("http://", "https://")):
            raise ValueError("garment_image_url must be a valid HTTP(S) URL")


class ClothsyServerClient:
    """Routes virtual try-on jobs strictly through the backend server."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: str = DEFAULT_CLOTHSY_BASE_URL,
        http_fn: Optional[Callable[[str, str, Optional[Dict[str, Any]], Dict[str, str]], Dict[str, Any]]] = None,
    ) -> None:
        self._api_key = api_key if api_key is not None else os.environ.get("CLOTHSY_API_KEY", "").strip()
        self.base_url = base_url.rstrip("/")
        self._http_fn = http_fn or self._default_http

    @property
    def has_live_key(self) -> bool:
        return bool(self._api_key)

    def _headers(self) -> Dict[str, str]:
        return {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
            "User-Agent": "FitPulse-AI/1.0",
        }

    @staticmethod
    def _default_http(method: str, url: str, payload: Optional[Dict[str, Any]], headers: Dict[str, str]) -> Dict[str, Any]:
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        with urllib.request.urlopen(req, timeout=25) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def submit_tryon(self, request: TryOnRequest, max_polls: int = 8, poll_interval_s: float = 0.0) -> Dict[str, Any]:
        request.validate()
        if not self.has_live_key:
            # Deterministic offline sandbox preview ($0 credits spent until live key is configured)
            return {
                "mode": "sandbox_preview",
                "job_id": f"vton_sandbox_{abs(hash((request.person_image_url, request.garment_image_url))) % 1000000:06d}",
                "status": "succeeded",
                "output_image_url": request.garment_image_url,
                "ai_generated_disclosure": "AI Virtual Try-On Preview (Clothsy key pending activation)",
                "multi_layer_ready": True,
            }

        start_payload = {
            "model_name": "tryon",
            "inputs": {
                "personImage": request.person_image_url,
                "garmentImage": request.garment_image_url,
                "category": request.garment_category,
            },
        }
        job = self._http_fn("POST", f"{self.base_url}/run", start_payload, self._headers())
        job_id = str(job.get("id", ""))
        if not job_id:
            raise RuntimeError(f"Clothsy /run response missing job id: {job}")

        status = str(job.get("status", "starting")).lower()
        cur = job
        for _ in range(max_polls):
            if status in ("succeeded", "completed"):
                return {
                    "mode": "live_clothsy_api",
                    "job_id": job_id,
                    "status": status,
                    "output_image_url": cur.get("output_url") or cur.get("output", {}).get("image_url", ""),
                    "ai_generated_disclosure": "Generated via Clothsy AI Virtual Try-On (consent verified)",
                    "multi_layer_ready": True,
                }
            if status in ("failed", "canceled", "error"):
                raise RuntimeError(f"Clothsy job {job_id} failed: {cur}")
            if poll_interval_s > 0:
                time.sleep(poll_interval_s)
            cur = self._http_fn("GET", f"{self.base_url}/status/{job_id}", None, self._headers())
            status = str(cur.get("status", "")).lower()

        raise TimeoutError(f"Clothsy job {job_id} did not complete within {max_polls} polls")

    def run_layered_outfit(
        self,
        base_person_url: str,
        garments: list,
        adult_consent_confirmed: bool = False,
    ) -> list:
        """
        Sequential multi-layer virtual try-on: saves intermediate result URL
        as the new person_image_url for the next garment layer.
        """
        current_person = base_person_url
        results = []
        for idx, g in enumerate(garments):
            req = TryOnRequest(
                person_image_url=current_person,
                garment_image_url=g["garment_image_url"],
                garment_category=g.get("category", "upper_body"),
                adult_consent_confirmed=adult_consent_confirmed,
                label_ai_generated=True,
            )
            res = self.submit_tryon(req)
            res["layer_index"] = idx
            res["garment_id"] = g.get("id", f"layer-{idx}")
            results.append(res)
            if res.get("output_image_url"):
                current_person = res["output_image_url"]
        return results
