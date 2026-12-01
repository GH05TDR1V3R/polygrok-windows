"""Signal Engine — Analiza whales con Claude Haiku y decide copiar"""
import os, json, time, requests
from dotenv import load_dotenv

load_dotenv("config/.env", override=True)

ANTHROPIC_KEY = os.getenv("ANTHROPIC_API_KEY", "")
HAIKU_MODEL = "claude-haiku-4-5"

def analyze_whale_trade(trade: dict) -> dict:
    """
    Usa Claude Haiku para analizar si un trade de whale vale la pena copiarlo.
    Retorna: {"signal": "BUY"/"SKIP", "confidence": 1-10, "reason": "..."}
    """
    if not ANTHROPIC_KEY:
        return {"signal": "SKIP", "confidence": 0, "reason": "ANTHROPIC_API_KEY no configurada"}

    prompt = f"""Eres un analista experto en Polymarket (mercados de predicción).

Un trader top ha hecho este movimiento:

Trader: {trade.get('trader_name', 'desconocido')}
Mercado: {trade.get('market', '?')}
Acción: {trade.get('side', '?')} 
Resultado: {trade.get('outcome', '?')}
Precio: ${trade.get('price', 0):.2f}
Tamaño: {trade.get('size', 0):.1f} USDC

Evalúa si debemos COPIAR este trade.
Reglas:
- Si es COMPRA a buen precio y el trader es consistente → BUY
- Si es VENTA (taking profit) → evaluar si copiar la venta
- Si el precio es malo o el mercado es oscuro → SKIP
- Confianza del 1 al 10

Responde SOLO en JSON:
{{"signal": "BUY"/"SKIP", "confidence": 1-10, "reason": "explicación"}}"""

    try:
        r = requests.post("https://api.anthropic.com/v1/messages",
            headers={
                "x-api-key": ANTHROPIC_KEY,
                "anthropic-version": "2023-06-01",
                "content-type": "application/json"
            },
            json={
                "model": HAIKU_MODEL,
                "max_tokens": 256,
                "system": "Responde SOLO en JSON válido. Sin markdown, sin texto extra.",
                "messages": [{"role": "user", "content": prompt}]
            },
            timeout=15)
        data = r.json()
        text = data["content"][0]["text"]
        return _parse_json(text)
    except Exception as e:
        return {"signal": "SKIP", "confidence": 0, "reason": f"Error API: {e}"}

def _parse_json(text: str) -> dict:
    """Extrae JSON de respuesta Haiku"""
    import re
    text = re.sub(r'```(?:json)?\s*\n?', '', text)
    text = re.sub(r'\n?```', '', text)
    start = text.find("{")
    end = text.rfind("}") + 1
    if start == -1 or end == 0:
        return {"signal": "SKIP", "confidence": 0, "reason": "JSON no encontrado"}
    try:
        return json.loads(text[start:end])
    except:
        return {"signal": "SKIP", "confidence": 0, "reason": "JSON inválido"}

def run(trade: dict) -> dict:
    """Ejecuta análisis completo de un trade de whale"""
    result = analyze_whale_trade(trade)
    print(f"[Signal] {trade.get('trader_name','?')} {trade.get('side','?')} "
          f"{trade.get('outcome','?')} → {result['signal']} "
          f"(conf: {result['confidence']}/10)")
    return result
