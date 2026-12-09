# FitPulse AI — Try-On Commerce & Size-Confidence Studio

Built for **HackTheFashion Global'26** (`Try-On Commerce` Track).

FitPulse AI combines:
1. **Strict Server-Side Clothsy AI Virtual Try-On Proxy (`server/clothsy_client.py`):** Reads `CLOTHSY_API_KEY` exclusively from backend environment variables (zero secrets in browser JavaScript or Git) and supports both async `POST /run` + `GET /status/{job_id}` polling and multi-layer outfit chaining (`top -> outer`).
2. **Responsible Try-On Compliance Guard:** Enforces explicit 18+ adult subject consent (`ConsentRequiredError` / HTTP `403`) and attaches explicit AI-generated image disclosures on every response.
3. **Fit-Confidence & Return-Reduction Analytics (`server/fit_engine.py`):** Computes garment size recommendations (`XS–XL`), drape ease adjustments, and projected merchant return-rate reductions.

## Quickstart
```bash
export CLOTHSY_API_KEY="your_server_side_key"
python -m server.app
```
Run automated verification (`16/16 PASS`):
```bash
python -m unittest discover -s tests -v
```
- **Live Interactive Studio:** https://briantrivo.github.io/fitpulse-hackthefashion/
