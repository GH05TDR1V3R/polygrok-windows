"""
News-Edge & Event Ingestion Engine (Crawler + Jev S1 + Grok S2)
================================================================
Monitorea noticias de última hora en tiempo real mediante RSS de alta frecuencia
(Google News, Politico, BBC, CoinDesk) y las empareja en milisegundos con mercados
activos de Polymarket.

Arquitectura en 3 niveles:
1. Crawler: Captura titulares breaking en 0.5s sin coste de API.
2. Catalyst Filter: Detecta palabras clave de catalizador ("wins", "resigns", "indicted", "ban").
3. Jev (S1): Filtro ultrarrápido con DeepSeek ($0.0001 / ~400ms) que responde Sí/No.
4. Grok (S2): Validación en profundidad con xAI Grok antes de autorizar el trade.
"""

import os
import sys
import time
import json
import functools
import xml.etree.ElementTree as ET
import requests
from dotenv import load_dotenv

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

print = functools.partial(print, flush=True)

load_dotenv("config/.env", override=True)

# Sesión HTTP compartida para velocidad óptima de conexión
_session = requests.Session()
_session.headers.update({
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/0.0.0.0 Safari/537.36"
})

# ── Feeds RSS de Alta Frecuencia ──────────────────────────────────
RSS_FEEDS = [
    "https://news.google.com/rss?hl=en-US&gl=US&ceid=US:en",
    "https://news.google.com/rss/headlines/section/topic/POLITICS?hl=en-US&gl=US&ceid=US:en",
    "https://news.google.com/rss/headlines/section/topic/BUSINESS?hl=en-US&gl=US&ceid=US:en",
    "https://rss.politico.com/politics-news.xml",
    "http://feeds.bbci.co.uk/news/world/rss.xml",
    "https://www.coindesk.com/arc/outboundfeeds/rss/",
]

# Palabras de impacto / catalizadores determinantes en noticias
CATALYST_WORDS = {
    "announce", "announces", "announced", "withdraw", "withdraws", "withdrawn",
    "resign", "resigns", "resigned", "quit", "quits", "drop", "drops", "dropped",
    "nominate", "nominated", "indict", "indicted", "arrest", "arrested", "charge",
    "charged", "win", "wins", "won", "elect", "elected", "approve", "approved",
    "reject", "rejected", "ban", "bans", "banned", "pass", "passed", "sign", "signed",
    "veto", "vetoed", "dead", "dies", "died", "kill", "killed", "hospital",
    "confirm", "confirms", "confirmed", "cut", "cuts", "hike", "hikes", "ruling",
    "ruled", "judge", "guilty", "verdict", "convict", "convicted", "extradite",
    "extradited", "agree", "agrees", "deal", "ceasefire", "attack", "strike"
}

# Stop words para el tokenizador
STOP_WORDS = {
    "will", "the", "in", "to", "of", "and", "a", "by", "on", "for", "is", "at",
    "be", "with", "after", "or", "an", "this", "that", "from", "as", "it", "are",
    "was", "were", "what", "which", "who", "whom", "have", "has", "had", "does",
    "did", "than", "more", "most", "about", "into", "over", "before", "between",
    "first", "round", "most", "votes", "next"
}

_seen_headlines: set = set()
_max_cache_size = 4000

_cached_markets: list = []
_last_markets_fetch: float = 0.0
MARKETS_CACHE_TTL = 120  # 2 minutos de TTL


def fetch_breaking_news() -> list[str]:
    """Descarga de forma ultrarrápida los titulares de los feeds RSS activos."""
    new_headlines = []

    for feed_url in RSS_FEEDS:
        try:
            r = _session.get(feed_url, timeout=3.5)
            if not r.ok:
                continue
            root = ET.fromstring(r.content)
            for it in root.findall(".//item"):
                title_elem = it.find("title")
                if title_elem is not None and title_elem.text:
                    raw_title = title_elem.text.strip()
                    title = raw_title.split(" - ")[0].strip()
                    if title and title not in _seen_headlines:
                        _seen_headlines.add(title)
                        new_headlines.append(title)
        except Exception:
            continue

    if len(_seen_headlines) > _max_cache_size:
        excess = len(_seen_headlines) - (_max_cache_size // 2)
        for _ in range(excess):
            _seen_headlines.pop()

    return new_headlines


def get_active_polymarket_events() -> list[dict]:
    """Obtiene y cachea los mercados activos de Polymarket."""
    global _cached_markets, _last_markets_fetch
    now = time.time()
    if _cached_markets and (now - _last_markets_fetch) < MARKETS_CACHE_TTL:
        return _cached_markets

    try:
        url = "https://gamma-api.polymarket.com/markets?active=true&closed=false&limit=150"
        r = _session.get(url, timeout=6)
        if r.ok:
            data = r.json()
            valid_markets = []
            for m in data:
                q = m.get("question", "")
                slug = m.get("slug", "")
                if not q or not slug:
                    continue
                q_lower = q.lower()
                if "up or down" in q_lower or "5m" in q_lower or "15m" in q_lower:
                    continue

                tokens = {
                    w.lower().strip("?,.:'\"()") for w in q.split()
                    if len(w) > 3 and w.lower() not in STOP_WORDS
                }

                valid_markets.append({
                    "id": m.get("id"),
                    "question": q,
                    "slug": slug,
                    "outcomes": m.get("outcomes", ["Yes", "No"]),
                    "clobTokenIds": m.get("clobTokenIds", []),
                    "outcomePrices": m.get("outcomePrices", []),
                    "volume": float(m.get("volume", 0) or 0),
                    "tokens": tokens
                })

            _cached_markets = valid_markets
            _last_markets_fetch = now
    except Exception as e:
        print(f"  [NewsCrawler] Error actualizando mercados Gamma: {e}")

    return _cached_markets


def match_headline_to_markets(headline: str, markets: list[dict]) -> list[tuple[dict, list[str]]]:
    """
    Emparejador semántico de alta velocidad con filtro de catalizador:
    1. Comprueba si el titular contiene al menos 1 palabra de impacto (CATALYST_WORDS).
    2. Comprueba coincidencia de entidades con el mercado (mínimo 2 tokens o token único fuerte).
    """
    h_words = [w.lower().strip("?,.:'\"()") for w in headline.split()]
    h_set = set(h_words)

    # Si el titular no contiene ninguna acción relevante, no es breaking news de resolución
    has_catalyst = bool(h_set & CATALYST_WORDS)

    matches = []
    for m in markets:
        matched_tokens = [tok for tok in m["tokens"] if tok in h_set or tok in headline.lower()]
        token_count = len(matched_tokens)

        # Regla: 2 tokens de coincidencia si hay catalizador, o 3 tokens si no hay catalizador explícito
        if (has_catalyst and token_count >= 2) or token_count >= 3:
            matches.append((m, matched_tokens))

    matches.sort(key=lambda x: len(x[1]), reverse=True)
    return matches


def classify_news_jev(headline: str, market_question: str) -> dict:
    """
    STAGE 1 — JEV (Clasificador Ultrarrápido):
    Utiliza DeepSeek API para responder en ~400ms si la noticia impacta
    o resuelve el mercado.
    """
    api_key = os.getenv("DEEPSEEK_API_KEY", "")
    if not api_key:
        return {"relevant": False, "reason": "Sin clave DeepSeek"}

    prompt = f"""You are JEV, an ultra-fast prediction market classifier.
Given a BREAKING NEWS HEADLINE and a POLYMARKET QUESTION:
Determine if this news definitively impacts, breaks, or resolves this prediction market.

NEWS: "{headline}"
POLYMARKET QUESTION: "{market_question}"

Respond ONLY with valid compact JSON (no markdown, no extra text):
{{
  "relevant": true or false,
  "favored_outcome": "Yes" or "No",
  "confidence": 1 to 10,
  "reason": "short explanation in max 10 words"
}}"""

    try:
        r = _session.post(
            "https://api.deepseek.com/chat/completions",
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json={
                "model": "deepseek-chat",
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0.0,
                "max_tokens": 70
            },
            timeout=3.5
        )
        if r.ok:
            raw = r.json()["choices"][0]["message"]["content"].strip()
            if raw.startswith("```"):
                raw = raw.split("```")[1]
                if raw.startswith("json"):
                    raw = raw[4:].strip()
            return json.loads(raw)
    except Exception as e:
        return {"relevant": False, "error": str(e)}

    return {"relevant": False, "reason": "Jev fallo"}


def validate_with_grok_s2(headline: str, market_question: str, jev_decision: dict) -> dict:
    """
    STAGE 2 — GROK (Confirmación de Inteligencia en Profundidad):
    Grok valida la credibilidad y autoriza el trade antes de disparar al CLOB.
    """
    xai_key = os.getenv("XAI_API_KEY", "")
    if not xai_key:
        return {"approved": True, "confidence": jev_decision.get("confidence", 8)}

    model = os.getenv("GROK_MODEL", "grok-4.20-0309-non-reasoning")
    prompt = f"""You are validating a high-stakes breaking news trade for Polymarket.
Headline: "{headline}"
Market: "{market_question}"
Fast Classifier (Jev) assessed: Favored Outcome = {jev_decision.get('favored_outcome')}, Confidence = {jev_decision.get('confidence')}/10.
Reason: {jev_decision.get('reason')}

Is this verified news that clearly gives an undeniable edge to this outcome?
Respond ONLY with compact JSON:
{{
  "approved": true or false,
  "confidence": 1 to 10,
  "grok_reason": "brief verification"
}}"""

    try:
        r = _session.post(
            "https://api.x.ai/v1/chat/completions",
            headers={"Authorization": f"Bearer {xai_key}", "Content-Type": "application/json"},
            json={
                "model": model,
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0.1,
                "max_tokens": 70
            },
            timeout=5.0
        )
        if r.ok:
            raw = r.json()["choices"][0]["message"]["content"].strip()
            if raw.startswith("```"):
                raw = raw.split("```")[1]
                if raw.startswith("json"):
                    raw = raw[4:].strip()
            return json.loads(raw)
    except Exception as e:
        print(f"  [Grok S2] Error: {e}")

    # Si Grok tiene timeout, respaldar con Jev si la confianza de Jev es >= 9
    return {
        "approved": jev_decision.get("confidence", 0) >= 9,
        "confidence": jev_decision.get("confidence", 8),
        "grok_reason": "Fallback Jev"
    }


def scan_news_edge() -> list[dict]:
    """
    Punto de entrada principal para el bucle de trading:
    1. Descarga nuevos titulares.
    2. Cruza con mercados activos de Polymarket.
    3. Clasifica mediante Jev S1.
    4. Valida mediante Grok S2.
    """
    headlines = fetch_breaking_news()
    if not headlines:
        return []

    markets = get_active_polymarket_events()
    if not markets:
        return []

    opportunities = []
    jev_calls_this_cycle = 0
    MAX_JEV_CALLS_PER_CYCLE = 3  # Mantener ciclo ágil

    for h in headlines:
        matches = match_headline_to_markets(h, markets)
        for market, matched_toks in matches[:2]:
            if jev_calls_this_cycle >= MAX_JEV_CALLS_PER_CYCLE:
                break

            jev_calls_this_cycle += 1
            jev_res = classify_news_jev(h, market["question"])

            if not jev_res.get("relevant") or jev_res.get("confidence", 0) < 8:
                continue

            outcome = str(jev_res.get("favored_outcome", "Yes")).capitalize()
            print(f"\n[NEWS-EDGE] 🔥 TITULAR CON IMPACTO DETECTADO:")
            print(f"  Titular: {h}")
            print(f"  Mercado: {market['question']}")
            print(f"  Jev S1:  Favorece {outcome} (Conf={jev_res.get('confidence')}/10) -> {jev_res.get('reason')}")

            grok_res = validate_with_grok_s2(h, market["question"], jev_res)
            approved = grok_res.get("approved", False)
            grok_conf = grok_res.get("confidence", jev_res.get("confidence", 8))

            if not approved or grok_conf < 8:
                print(f"  Grok S2: ⛔ Descartado: {grok_res.get('grok_reason','')}")
                continue

            print(f"  Grok S2: ⚡ APROBADO (Conf={grok_conf}/10): {grok_res.get('grok_reason','Confirmado')}")

            # Resolver token_id
            outcomes_list = market.get("outcomes", ["Yes", "No"])
            if isinstance(outcomes_list, str):
                try: outcomes_list = json.loads(outcomes_list)
                except: outcomes_list = ["Yes", "No"]

            token_ids = market.get("clobTokenIds", [])
            if isinstance(token_ids, str):
                try: token_ids = json.loads(token_ids)
                except: token_ids = []

            token_id = ""
            outcome_idx = 0
            for idx, o in enumerate(outcomes_list):
                if o.lower() == outcome.lower() and idx < len(token_ids):
                    token_id = token_ids[idx]
                    outcome_idx = idx
                    break

            if not token_id and token_ids:
                token_id = token_ids[0]

            prices = market.get("outcomePrices", [])
            if isinstance(prices, str):
                try: prices = json.loads(prices)
                except: prices = [0.5, 0.5]

            current_p = 0.50
            if outcome_idx < len(prices):
                try: current_p = float(prices[outcome_idx])
                except: current_p = 0.50

            if current_p >= 0.88:
                print(f"  [NewsCrawler] ⛔ Mercado ya ajustado (${current_p:.2f} >= $0.88) — skip")
                continue

            opp = {
                "type": "news_edge",
                "headline": h,
                "market": market["question"],
                "slug": market["slug"],
                "token_id": token_id,
                "outcome": outcome,
                "outcome_index": outcome_idx,
                "price": current_p,
                "confidence": grok_conf,
                "reason": f"[NEWS-EDGE] {h[:40]} | Jev: {jev_res.get('reason','')[:25]}",
                "ev_pct": round((1.0 - current_p) / current_p * 100, 1) if current_p > 0 else 50.0
            }
            opportunities.append(opp)
            return opportunities

    return opportunities


if __name__ == "__main__":
    print("=== TEST NEWS-EDGE ENGINE (CRAWLER + JEV + GROK) ===")
    print("Descargando titulares y evaluando confluencia en tiempo real...")
    t0 = time.time()
    opps = scan_news_edge()
    elapsed = time.time() - t0
    print(f"\nEscaneo completado en {elapsed:.2f}s | Oportunidades encontradas: {len(opps)}")
    for op in opps:
        print(f"  * {op['outcome']} @ ${op['price']:.2f} en '{op['market']}'")
        print(f"    Razón: {op['reason']}")
