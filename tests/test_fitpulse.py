import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server.clothsy_client import ClothsyServerClient, ConsentRequiredError, TryOnRequest
from server.fit_engine import evaluate_fit_confidence


class TestClothsyServerIsolationAndCompliance(unittest.TestCase):
    def test_rejects_without_adult_consent(self):
        client = ClothsyServerClient(api_key="")
        req = TryOnRequest(
            person_image_url="https://example.com/model.jpg",
            garment_image_url="https://example.com/jacket.jpg",
            adult_consent_confirmed=False,
        )
        with self.assertRaises(ConsentRequiredError):
            client.submit_tryon(req)

    def test_rejects_when_ai_disclosure_disabled(self):
        client = ClothsyServerClient(api_key="")
        req = TryOnRequest(
            person_image_url="https://example.com/model.jpg",
            garment_image_url="https://example.com/jacket.jpg",
            adult_consent_confirmed=True,
            label_ai_generated=False,
        )
        with self.assertRaises(ConsentRequiredError):
            client.submit_tryon(req)

    def test_rejects_non_http_urls(self):
        client = ClothsyServerClient(api_key="")
        req = TryOnRequest(
            person_image_url="file:///etc/passwd",
            garment_image_url="https://example.com/shirt.jpg",
            adult_consent_confirmed=True,
        )
        with self.assertRaises(ValueError):
            client.submit_tryon(req)

    def test_no_api_key_or_bearer_secret_in_frontend_html(self):
        web_html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("CLOTHSY_API_KEY", web_html)
        self.assertNotIn("Bearer ", web_html)
        self.assertNotIn("api.clothsyai.fabricvton.com", web_html)

    def test_offline_sandbox_fallback_when_key_unset(self):
        client = ClothsyServerClient(api_key="")
        self.assertFalse(client.has_live_key)
        res = client.submit_tryon(
            TryOnRequest(
                person_image_url="https://example.com/model.jpg",
                garment_image_url="https://example.com/blazer.jpg",
                adult_consent_confirmed=True,
            )
        )
        self.assertEqual(res["mode"], "sandbox_preview")
        self.assertEqual(res["status"], "succeeded")
        self.assertIn("AI Virtual Try-On", res["ai_generated_disclosure"])


class TestLiveClothsyApiContractAndChaining(unittest.TestCase):
    def test_live_run_and_status_polling_contract(self):
        calls = []

        def fake_http(method, url, payload, headers):
            calls.append((method, url, payload, headers))
            if url.endswith("/run"):
                return {"id": "vton_job_4242", "status": "starting"}
            if len(calls) == 2:
                return {"id": "vton_job_4242", "status": "processing"}
            return {"id": "vton_job_4242", "status": "succeeded", "output_url": "https://cdn.clothsy.test/out_4242.png"}

        client = ClothsyServerClient(api_key="test_secret_token", http_fn=fake_http)
        self.assertTrue(client.has_live_key)
        res = client.submit_tryon(
            TryOnRequest(
                person_image_url="https://example.com/p1.jpg",
                garment_image_url="https://example.com/g1.jpg",
                adult_consent_confirmed=True,
            ),
            max_polls=5,
        )
        self.assertEqual(res["mode"], "live_clothsy_api")
        self.assertEqual(res["job_id"], "vton_job_4242")
        self.assertEqual(res["output_image_url"], "https://cdn.clothsy.test/out_4242.png")
        self.assertEqual(calls[0][0], "POST")
        self.assertEqual(calls[0][3]["Authorization"], "Bearer test_secret_token")
        self.assertEqual(calls[1][0], "GET")

    def test_failed_job_raises_runtime_error(self):
        def fake_http(method, url, payload, headers):
            return {"id": "vton_bad", "status": "failed"}

        client = ClothsyServerClient(api_key="secret", http_fn=fake_http)
        with self.assertRaises(RuntimeError):
            client.submit_tryon(
                TryOnRequest("https://example.com/p.jpg", "https://example.com/g.jpg", adult_consent_confirmed=True)
            )

    def test_timeout_when_job_never_finishes(self):
        def fake_http(method, url, payload, headers):
            return {"id": "vton_slow", "status": "processing"}

        client = ClothsyServerClient(api_key="secret", http_fn=fake_http)
        with self.assertRaises(TimeoutError):
            client.submit_tryon(
                TryOnRequest("https://example.com/p.jpg", "https://example.com/g.jpg", adult_consent_confirmed=True),
                max_polls=2,
            )

    def test_multi_layer_outfit_chains_intermediate_url(self):
        observed_inputs = []

        def fake_http(method, url, payload, headers):
            if url.endswith("/run"):
                observed_inputs.append(payload["inputs"]["personImage"])
                idx = len(observed_inputs)
                return {"id": f"job_{idx}", "status": "succeeded", "output_url": f"https://cdn.test/layer_{idx}.png"}
            return {}

        client = ClothsyServerClient(api_key="secret", http_fn=fake_http)
        out = client.run_layered_outfit(
            base_person_url="https://example.com/base.jpg",
            garments=[
                {"id": "top", "garment_image_url": "https://example.com/knit.jpg", "category": "upper_body"},
                {"id": "outer", "garment_image_url": "https://example.com/trench.jpg", "category": "outerwear"},
            ],
            adult_consent_confirmed=True,
        )
        self.assertEqual(len(out), 2)
        self.assertEqual(observed_inputs, ["https://example.com/base.jpg", "https://cdn.test/layer_1.png"])


class TestFitConfidenceEngine(unittest.TestCase):
    def test_recommends_medium_for_standard_m_measurements(self):
        res = evaluate_fit_confidence(chest_cm=97, waist_cm=81, shoulder_cm=45, fit_style="regular")
        self.assertEqual(res["recommended_size"], "M")
        self.assertGreater(res["fit_confidence_pct"], 90.0)
        self.assertLess(res["projected_return_rate_pct"], res["baseline_return_rate_pct"])

    def test_recommends_xl_for_large_measurements(self):
        res = evaluate_fit_confidence(chest_cm=112, waist_cm=96, shoulder_cm=49.5, fit_style="slim")
        self.assertEqual(res["recommended_size"], "XL")

    def test_relaxed_ease_adjusts_fit_recommendation(self):
        res = evaluate_fit_confidence(chest_cm=94, waist_cm=78, shoulder_cm=44, fit_style="relaxed")
        self.assertIn(res["recommended_size"], ("S", "M"))

    def test_rejects_out_of_bounds_measurements(self):
        with self.assertRaises(ValueError):
            evaluate_fit_confidence(chest_cm=30, waist_cm=20, shoulder_cm=10)

    def test_rejects_invalid_fit_style(self):
        with self.assertRaises(ValueError):
            evaluate_fit_confidence(chest_cm=96, waist_cm=80, shoulder_cm=44, fit_style="bespoke")

    def test_gitignore_protects_env_files(self):
        gi = (ROOT / ".gitignore").read_text(encoding="utf-8")
        self.assertIn(".env", gi)
        self.assertIn(".env.local", gi)

    def test_readme_documents_live_url(self):
        rm = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("https://briantrivo.github.io/fitpulse-hackthefashion/", rm)


if __name__ == "__main__":
    unittest.main()
