"""
LLM Consensus Verifier — Claude + Grok (POLY-GROK)
==================================================
Capa LENTA de verificación para el Resolution Sniper (mercados de días, NO 5m).
- Claude (con búsqueda web) responde si el resultado ya está decidido.
- Grok (xAI) da una segunda opinión.
- Modo consenso: sólo aprueba si TODOS los disponibles aprueban con prob >= LLM_MIN_PROB.
Nunca se usa en el camino rápido (terminal snipe / 5m): ahí decide la matemática.

.env:
  LLM_VERIFIER=consensus | claude | grok | deepseek   (por defecto consensus)
  LLM_CLAUDE_MODEL=claude-sonnet-5-5   LLM_MIN_PROB=0.95   LLM_TIMEOUT=45
"""
import os, json, re
import requests

LLM_MIN_PROB = float(os.getenv("LLM_MIN_PROB", "0.95"))
TIMEOUT = float(os.getenv("LLM_TIMEOUT", "45"))

PROMPT = """Eres un verificador de mercados de predicción. Hoy es {today} (UTC).
Mercado: "{q}"
Resultado que queremos COMPRAR: "{outcome}" a {price:.3f} USDC (paga 1.00 si gana).
Fecha de cierre: {end}

Busca información ACTUAL. ¿Ese resultado ya está decidido o es prácticamente seguro?
Sé escéptico: si no hay confirmación oficial o de fuentes fiables, la probabilidad NO debe superar 0.90.
Responde SOLO con JSON: {{"real_probability": 0.0-1.0, "decided": true/false, "summary": "max 25 palabras", "sources": ["url"]}}"""


def _parse_json(txt: str) -> dict:
    m = re.search(r"\{.*\}", txt or "", re.S)
    if not m:
        return {}
    try:
        return json.loads(m.group(0))
    except Exception:
        return {}


def ask_claude(prompt: str) -> dict:
    key = os.getenv("ANTHROPIC_API_KEY", "").strip()
    if len(key) < 40:
        return {"error": "sin ANTHROPIC_API_KEY válida"}
    body = {
        "model": os.getenv("LLM_CLAUDE_MODEL", "claude-sonnet-5-5"),
        "max_tokens": 800,
        "messages": [{"role": "user", "content": prompt}],
        "tools": [{"type": "web_search_20250305", "name": "web_search", "max_uses": 3}],
    }
    try:
        r = requests.post("https://api.anthropic.com/v1/messages", json=body, timeout=TIMEOUT,
                          headers={"x-api-key": key, "anthropic-version": "2023-06-01",
                                   "content-type": "application/json"})
        if not r.ok:
            return {"error": f"Claude HTTP {r.status_code}: {r.text[:120]}"}
        txt = "".join(b.get("text", "") for b in r.json().get("content", []) if b.get("type") == "text")
        return _parse_json(txt) or {"error": "Claude sin JSON"}
    except Exception as e:
        return {"error": f"Claude: {e}"}


def ask_grok(prompt: str) -> dict:
    key = os.getenv("XAI_API_KEY", "").strip()
    if len(key) < 20:
        return {"error": "sin XAI_API_KEY"}
    body = {"model": os.getenv("GROK_MODEL", "grok-4.20-0309-non-reasoning"),
            "messages": [{"role": "user", "content": prompt}], "temperature": 0}
    try:
        r = requests.post("https://api.x.ai/v1/chat/completions", json=body, timeout=TIMEOUT,
                          headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
        if not r.ok:
            return {"error": f"Grok HTTP {r.status_code}: {r.text[:120]}"}
        txt = r.json()["choices"][0]["message"]["content"]
        return _parse_json(txt) or {"error": "Grok sin JSON"}
    except Exception as e:
        return {"error": f"Grok: {e}"}


def verify_resolution(market_q: str, outcome: str, price: float, end_date: str) -> dict:
    """Mismo formato que verify_with_deepseek: {approved, prob, ev_pct, confidence, summary}."""
    import datetime
    mode = os.getenv("LLM_VERIFIER", "consensus").lower()
    prompt = PROMPT.format(today=datetime.datetime.utcnow().strftime("%Y-%m-%d %H:%M"),
                           q=market_q, outcome=outcome, price=price, end=end_date)
    votes = {}
    if mode in ("consensus", "claude"):
        votes["claude"] = ask_claude(prompt)
    if mode in ("consensus", "grok"):
        votes["grok"] = ask_grok(prompt)

    valid = {k: v for k, v in votes.items() if "error" not in v}
    for k, v in votes.items():
        if "error" in v:
            print(f"  [LLM-Consensus] {k}: {v['error']}")
    if not valid:
        return {"approved": False, "prob": 0.0, "ev_pct": 0.0, "confidence": 0,
                "summary": "Rechazado: ningún LLM disponible"}

    probs = [float(v.get("real_probability", 0) or 0) for v in valid.values()]
    prob = min(probs)                                    # el más escéptico manda
    decided = all(bool(v.get("decided")) for v in valid.values())
    approved = decided and prob >= LLM_MIN_PROB and prob > price + 0.02
    if mode == "consensus" and "claude" not in valid:
        approved = False                                 # sin búsqueda web real no se aprueba
    summ = " | ".join(f"{k}:{float(v.get('real_probability',0) or 0):.2f} {str(v.get('summary',''))[:60]}"
                      for k, v in valid.items())
    return {"approved": approved, "prob": prob,
            "ev_pct": round((prob - price) * 100, 1),
            "confidence": 9 if approved else 3, "summary": summ}
