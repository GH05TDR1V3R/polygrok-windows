import os, sys, json, time, re, requests
from dotenv import load_dotenv

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

load_dotenv("config/.env", override=True)

XAI_API_KEY = os.getenv("XAI_API_KEY", "").strip()
GROK_MODEL = os.getenv("GROK_MODEL", "grok-4.20-0309-non-reasoning").strip()
GROK_TIMEOUT = float(os.getenv("GROK_TIMEOUT_SECONDS", "8"))
GROK_MIN_CONF = int(os.getenv("GROK_MIN_CONFIDENCE", "6"))
GROK_VALIDATION_ENABLED = os.getenv("GROK_VALIDATION_ENABLED", "true").lower() == "true"
GROK_FALLBACK_APPROVE = os.getenv("GROK_FALLBACK_APPROVE", "false").lower() == "true"

XAI_ENDPOINT = "https://api.x.ai/v1/chat/completions"

# Caché temporal para no saturar la API con el mismo mercado (slug_outcome -> (result, timestamp))
_grok_cache = {}
CACHE_TTL_SECONDS = 600  # 10 minutos de caché por mercado

def is_grok_configured() -> bool:
    """Comprueba si la API key de xAI está presente y configurada."""
    key = os.getenv("XAI_API_KEY", "").strip()
    return bool(key and key != "xai-..." and len(key) > 10)

def validate_signal(opp: dict) -> dict:
    """Valida una oportunidad cuantitativa consultando a Grok (xAI).
    
    Devuelve un dict con:
      - approved (bool): True si Grok confirma la entrada
      - confidence (int): 1-10
      - catalyst_detected (bool): True si detectó catalizador/noticia
      - estimated_prob (float): Probabilidad estimada por Grok
      - reason (str): Justificación concisa
    """
    if not GROK_VALIDATION_ENABLED:
        return {
            "approved": True,
            "confidence": opp.get("confidence", 5),
            "catalyst_detected": False,
            "estimated_prob": opp.get("price", 0.5),
            "reason": "Grok validation disabled"
        }

    key = os.getenv("XAI_API_KEY", "").strip()
    if not key or key == "xai-..." or len(key) < 10:
        return {
            "approved": True,
            "confidence": opp.get("confidence", 5),
            "catalyst_detected": False,
            "estimated_prob": opp.get("price", 0.5),
            "reason": "XAI_API_KEY no configurada (pass-through quant)"
        }

    market = opp.get("market", {})
    slug = market.get("slug", "") or opp.get("slug", "")
    outcome = opp.get("outcome", "Yes")
    cache_key = f"{slug}_{outcome}"

    now = time.time()
    if cache_key in _grok_cache:
        cached_res, cached_ts = _grok_cache[cache_key]
        if now - cached_ts < CACHE_TTL_SECONDS:
            return cached_res

    question = market.get("question", "?")
    prices = market.get("outcomePrices", [])
    outcomes = market.get("outcomes", ["Yes", "No"])
    volume = float(market.get("volume", 0) or 0)
    liquidity = float(market.get("liquidity", 0) or 0)
    proposed_price = opp.get("price", 0.5)
    signal_type = opp.get("type", "repricing")
    quant_reason = opp.get("reason", "")

    prices_desc = []
    if isinstance(prices, list) and isinstance(outcomes, list):
        for i in range(min(len(prices), len(outcomes))):
            try:
                p_val = float(prices[i]) * 100
                prices_desc.append(f"{outcomes[i]}: {p_val:.1f}%")
            except Exception:
                pass
    prices_str = " | ".join(prices_desc) if prices_desc else f"Precio propuesto: ${proposed_price:.2f}"

    system_prompt = (
        "Eres un QUANT RISK MANAGER ADVERSARIAL Y HOSTIL en Polymarket. "
        "Tu misión principal es RECHAZAR y DESTRUIR propuestas de trade buscando todas las trampas posibles: "
        "sesgos de ruido, liquidez fantasma en el book, eventos ya descontados, spreads destructivos, o contrapartes informadas. "
        "Asume que la señal es ruido hasta que se demuestre lo contrario. "
        "Si no puedes identificar el mecanismo económico exacto de por qué la contraparte que vende a este precio pierde dinero, RECHAZA. "
        "Responde EXCLUSIVAMENTE un objeto JSON válido sin bloques markdown ni texto antes o después."
    )

    user_prompt = f"""AUDITORÍA HOSTIL DE ENTRADA EN POLYMARKET:
MERCADO: "{question}"
PRECIOS ACTUALES: {prices_str}
VOLUMEN: ${volume:,.0f} | LIQUIDEZ: ${liquidity:,.0f}
SEÑAL PROPUESTA: COMPRAR "{outcome}" a ${proposed_price:.2f} (Probabilidad implícita {proposed_price*100:.1f}%)
JUSTIFICACIÓN QUANT: {signal_type.upper()} ({quant_reason})

Preguntas de control adversarial:
1. MECANISMO ECONÓMICO: ¿Quién es la contraparte que vende a ${proposed_price:.2f}? ¿Es dinero minorista desinformado, un market maker capturando spread, o alguien con mejor información?
2. TRAMPA DE LIQUIDEZ / SPREAD: ¿El precio es ejecutable y rentable tras comisiones y deslizamiento, o es una trampa de libro ilíquido?
3. CATALIZADOR / EVENTO: ¿Existe un hecho verificable o noticia real, o es solo fluctuación de ruido?

Instrucción estricta:
Si hay la menor duda de que la contraparte sabe más que nosotros o que es simple ruido, responde "signal": "RECHAZAR". Solo si el valor esperado positivo (+EV) es indiscutible y el mecanismo económico está claro, responde "CONFIRMAR".

Responde SOLO este JSON exacto:
{{
  "signal": "CONFIRMAR" o "RECHAZAR",
  "confidence": <número entero 1 a 10>,
  "counterparty_flaw": "<quién pierde al otro lado y por qué>",
  "catalyst_detected": <true o false>,
  "estimated_prob": <probabilidad estimada 0.01 a 0.99>,
  "reason": "<máximo 14 palabras explicando veredicto adversarial>"
}}"""

    model_name = os.getenv("GROK_MODEL", GROK_MODEL).strip()
    headers = {
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json"
    }
    payload = {
        "model": model_name,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt}
        ],
        "temperature": 0.15,
        "max_tokens": 180
    }

    try:
        t0 = time.time()
        resp = requests.post(XAI_ENDPOINT, headers=headers, json=payload, timeout=GROK_TIMEOUT)
        elapsed = time.time() - t0

        if resp.status_code == 200:
            data = resp.json()
            raw_text = data["choices"][0]["message"]["content"].strip()
            # Limpiar posibles bloques markdown ```json ... ```
            cleaned = re.sub(r'```(?:json)?\s*', '', raw_text)
            cleaned = re.sub(r'```\s*', '', cleaned).strip()
            
            # Buscar el objeto JSON
            start = cleaned.find("{")
            end = cleaned.rfind("}") + 1
            if start != -1 and end > start:
                parsed = json.loads(cleaned[start:end])
                signal = parsed.get("signal", "").upper()
                confidence = int(parsed.get("confidence", 5))
                catalyst = bool(parsed.get("catalyst_detected", False))
                prob = float(parsed.get("estimated_prob", proposed_price))
                reason = parsed.get("reason", "Auditado por Grok")
                counterparty_flaw = parsed.get("counterparty_flaw", "Mecanismo estándar")

                is_approved = (signal == "CONFIRMAR") and (confidence >= GROK_MIN_CONF)

                result = {
                    "approved": is_approved,
                    "confidence": confidence,
                    "catalyst_detected": catalyst,
                    "estimated_prob": prob,
                    "counterparty_flaw": counterparty_flaw,
                    "reason": f"Grok Adversarial ({model_name}, {elapsed:.2f}s): {reason}",
                    "elapsed": elapsed
                }
                _grok_cache[cache_key] = (result, now)
                return result
            else:
                print(f"  [GROK] ⚠️ No se encontró JSON en respuesta: {raw_text[:80]}")
        else:
            print(f"  [GROK] ⚠️ Error HTTP {resp.status_code}: {resp.text[:120]}")

    except requests.exceptions.Timeout:
        print(f"  [GROK] ⏱️ Timeout ({GROK_TIMEOUT}s) consultando {model_name}")
    except Exception as e:
        print(f"  [GROK] ⚠️ Excepción consultando Grok: {e}")

    # Fallback si falla la llamada
    fallback_result = {
        "approved": GROK_FALLBACK_APPROVE,
        "confidence": opp.get("confidence", 5),
        "catalyst_detected": False,
        "estimated_prob": proposed_price,
        "reason": f"Grok API no disponible (fallback approve={GROK_FALLBACK_APPROVE})"
    }
    return fallback_result
