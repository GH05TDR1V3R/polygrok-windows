"""
Weather Markets Sniper — Arbitraje Meteorológico de Alta Probabilidad
======================================================================
Inspirado en la estrategia de @0xKorens ($19,000 profit/mes en Polymarket) y PolyWeather:
1. Monitorea mercados de temperatura máxima diaria en ciudades clave:
   - Tokyo, Busan, Seoul, Seattle, Warsaw, Helsinki, London, Paris, New York
2. Consulta Open-Meteo en tiempo real (temperatura actual observada + max pronosticada).
3. Si la temperatura actual observada ya ha tocado o superado el umbral, la probabilidad
   real de YES es casi del 100% mientras las órdenes límite del CLOB aún cotizan a 60-80¢.
4. Genera señales de snipe con edge matemático determinista.
"""

import os
import sys
import json
import time
import re
import requests

GAMMA = "https://gamma-api.polymarket.com"
OPEN_METEO = "https://api.open-meteo.com/v1/forecast"

CITIES = {
    "tokyo":     {"lat": 35.6762, "lon": 139.6503, "tz": "Asia/Tokyo", "name": "Tokyo"},
    "busan":     {"lat": 35.1796, "lon": 129.0756, "tz": "Asia/Seoul", "name": "Busan"},
    "seoul":     {"lat": 37.5665, "lon": 126.9780, "tz": "Asia/Seoul", "name": "Seoul"},
    "seattle":   {"lat": 47.6062, "lon": -122.3321, "tz": "America/Los_Angeles", "name": "Seattle"},
    "warsaw":    {"lat": 52.2297, "lon": 21.0122,  "tz": "Europe/Warsaw", "name": "Warsaw"},
    "helsinki":  {"lat": 60.1699, "lon": 24.9384,  "tz": "Europe/Helsinki", "name": "Helsinki"},
    "london":    {"lat": 51.5074, "lon": -0.1278,  "tz": "Europe/London", "name": "London"},
    "new york":  {"lat": 40.7128, "lon": -74.0060, "tz": "America/New_York", "name": "New York"},
}

_weather_cache = {}
_cache_ts = 0


def fetch_city_weather(city_key: str) -> dict:
    """Consulta la temperatura actual y la máxima pronosticada para una ciudad vía Open-Meteo."""
    if city_key not in CITIES:
        return {}

    conf = CITIES[city_key]
    params = {
        "latitude": conf["lat"],
        "longitude": conf["lon"],
        "current": "temperature_2m",
        "daily": "temperature_2m_max",
        "timezone": conf["tz"]
    }
    try:
        r = requests.get(OPEN_METEO, params=params, timeout=5)
        if r.ok:
            data = r.json()
            curr = data.get("current", {}).get("temperature_2m", 0.0)
            daily_max = data.get("daily", {}).get("temperature_2m_max", [0.0])[0]
            return {
                "city": conf["name"],
                "current_temp": float(curr),
                "forecast_max": float(daily_max)
            }
    except Exception:
        pass
    return {}


def scan_weather_markets() -> list:
    """Escanea mercados de temperatura activos en Polymarket Gamma API."""
    candidates = []
    try:
        # Paginamos los primeros 250 mercados
        for offset in (0, 100):
            r = requests.get(f"{GAMMA}/markets?active=true&closed=false&limit=100&offset={offset}", timeout=7)
            if not r.ok:
                continue
            markets = r.json() or []
            for m in markets:
                q = (m.get("question") or "").lower()
                # Filtrar si menciona temperatura o grados
                if any(w in q for w in ["temperature", "highest temp", "°c", "celsius", "°f", "fahrenheit"]):
                    candidates.append(m)
                # O si menciona alguna ciudad clave con 'highest'
                elif any(c in q for c in CITIES) and any(w in q for w in ["highest", "heat", "degree", "weather"]):
                    candidates.append(m)
    except Exception as e:
        print(f"  [WeatherSniper] Error escaneando Gamma: {e}")
    return candidates


def parse_temperature_target(question: str) -> tuple[str, float, str]:
    """
    Extrae la ciudad, temperatura objetivo y la condición (>= o <=).
    Retorna (city_key, target_temp, condition)
    """
    q_low = question.lower()
    city_found = None
    for c in CITIES:
        if c in q_low:
            city_found = c
            break

    if not city_found:
        return ("", 0.0, "")

    # Buscar patrones como "24°C", "24 c", "75°F"
    match = re.search(r"(\d{1,3}(?:\.\d)?)\s*(?:°?c|celsius|°?f|fahrenheit)", q_low)
    if not match:
        # Buscar solo número si está precedido por "reach" o "exceed"
        match = re.search(r"(?:reach|exceed|be|hit)\s*(\d{1,3}(?:\.\d)?)", q_low)

    if not match:
        return (city_found, 0.0, "")

    target_temp = float(match.group(1))

    # Detectar condición
    condition = ">="
    if any(w in q_low for w in ["below", "less than", "under", "not exceed"]):
        condition = "<="

    return (city_found, target_temp, condition)


def run(usdc_balance: float) -> list:
    """
    Ejecuta el ciclo de detección de arbitraje meteorológico.
    Retorna lista de señales listas para ejecutar.
    """
    print("\n  ═══ PATH W: WEATHER MARKETS SNIPER (PolyWeather) ═══")
    markets = scan_weather_markets()
    print(f"  [WeatherSniper] {len(markets)} mercados meteorológicos activos encontrados")

    signals = []
    if not markets:
        return []

    for m in markets:
        q = m.get("question", "")
        city_key, target_temp, condition = parse_temperature_target(q)
        if not city_key or target_temp == 0.0:
            continue

        w_data = fetch_city_weather(city_key)
        if not w_data:
            continue

        curr_temp = w_data["current_temp"]
        max_temp = w_data["forecast_max"]

        prices = m.get("outcomePrices", "[]")
        if isinstance(prices, str):
            prices = json.loads(prices)
        outcomes = m.get("outcomes", '["Yes","No"]')
        if isinstance(outcomes, str):
            outcomes = json.loads(outcomes)
        token_ids = m.get("clobTokenIds", [])
        if isinstance(token_ids, str):
            token_ids = json.loads(token_ids)

        if not prices or len(prices) < 2 or not token_ids:
            continue

        p_yes = float(prices[0])
        p_no = float(prices[1])

        # CASO 1: Condición >= superada en tiempo real
        # Si la temperatura observada actual ya es >= target, YES es prácticamente 100% certero
        if condition == ">=" and curr_temp >= target_temp:
            edge = 1.0 - p_yes
            if edge >= 0.15 and p_yes <= 0.85: # Descuento mínimo de 15¢
                print(f"  [WeatherSniper] ⚡ EDGE DETERMINISTA: {w_data['city']} ya alcanzó {curr_temp}°C >= {target_temp}°C | YES cuesta {p_yes:.2f}$ (Edge: +{edge*100:.1f}%)")
                signals.append({
                    "type": "weather_snipe",
                    "market": q,
                    "token_id": token_ids[0],
                    "outcome": "Yes",
                    "price": p_yes,
                    "size": min(max(usdc_balance * 0.20, 3.0), 8.0),
                    "confidence": 10,
                    "reason": f"TEMPERATURA ALCANZADA ({curr_temp}°C >= {target_temp}°C) - Edge +{edge*100:.1f}%",
                    "city": w_data["city"]
                })

        # CASO 2: Condición >= imposible de alcanzar (temperatura máxima pronosticada muy lejana)
        elif condition == ">=" and max_temp < (target_temp - 2.5):
            edge = 1.0 - p_no
            if edge >= 0.12 and p_no <= 0.88:
                print(f"  [WeatherSniper] ⚡ EDGE NO: {w_data['city']} máx pronosticada {max_temp}°C << {target_temp}°C | NO cuesta {p_no:.2f}$")
                signals.append({
                    "type": "weather_snipe",
                    "market": q,
                    "token_id": token_ids[1],
                    "outcome": "No",
                    "price": p_no,
                    "size": min(max(usdc_balance * 0.15, 3.0), 6.0),
                    "confidence": 8,
                    "reason": f"TEMPERATURA INALCANZABLE (Pronóstico {max_temp}°C < {target_temp}°C) - Edge +{edge*100:.1f}%",
                    "city": w_data["city"]
                })

    print(f"  [WeatherSniper] {len(signals)} oportunidad(es) meteorológica(s) detectada(s)")
    return signals
