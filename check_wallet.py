"""Check if wallet has proxy wallet on Polymarket"""
import os
import requests, json
from dotenv import load_dotenv

load_dotenv("config/.env", override=True)

# (your Polygon wallet address) — filled from config/.env when present
wallet = os.getenv("WALLET_ADDRESS") or os.getenv("POLYGON_WALLET") or "0x0000000000000000000000000000000000000000"

# Official Circle native USDC on Polygon PoS (public token contract, not a user wallet):
# https://developers.circle.com/stablecoins/usdc-contract-addresses
usdc_contract = "0x3c499c542cEF5E3811e1192ce70d8cC03d5c3359"
data = "0x70a08231000000000000000000000000" + wallet[2:].lower()
payload = json.dumps({"jsonrpc":"2.0","method":"eth_call",
    "params":[{"to": usdc_contract, "data": data}, "latest"], "id":1})
r = requests.post("https://1rpc.io/matic", data=payload,
    headers={"Content-Type":"application/json"}, timeout=8)
usdc = int(r.json()["result"], 16) / 1e6
print(f"USDC en wallet: ${usdc:.2f}")

# 2. Check MATIC/POL balance
matic_data = "0x70a08231000000000000000000000000" + wallet[2:].lower()
payload2 = json.dumps({"jsonrpc":"2.0","method":"eth_getBalance",
    "params":[wallet, "latest"], "id":1})
r2 = requests.post("https://1rpc.io/matic", data=payload2,
    headers={"Content-Type":"application/json"}, timeout=8)
matic = int(r2.json()["result"], 16) / 1e18
print(f"MATIC en wallet: {matic:.2f}")

# 3. Check for proxy wallet via Data API
r3 = requests.get(f"https://data-api.polymarket.com/trades?limit=50", timeout=8)
if r3.ok:
    trades = r3.json()
    # Check if ANY trade involves our wallet or a proxy of it
    wallet_lower = wallet.lower()
    our_trades = [t for t in trades if t.get("proxyWallet", "").lower() == wallet_lower or t.get("maker_address", "").lower() == wallet_lower]
    print(f"\nOur trades found: {len(our_trades)}")
    for t in our_trades[:3]:
        print(f"  proxyWallet: {t.get('proxyWallet','?')[:20]}...")
        print(f"  {t.get('outcome','?')} @ {t.get('price','?')}")

    # Show unique proxy wallets
    proxies = set(t.get("proxyWallet", "").lower() for t in trades)
    print(f"\nUnique proxy wallets in last 50 trades: {len(proxies)}")
    # Check if our wallet appears as any proxy
    if wallet_lower in proxies:
        print("OK: wallet encontrada como proxyWallet en trades!")
    else:
        print("Wallet NO encontrada como proxyWallet")
        # Maybe the wallet is a maker_address somewhere
        for t in trades:
            if t.get("maker_address", "").lower() == wallet_lower:
                print(f"  Pero wallet aparece como maker_address en trade!")
                break

# 4. Check Polymarket user API
r4 = requests.get(f"https://data-api.polymarket.com/profile?address={wallet}", timeout=8)
if r4.ok:
    profile = r4.json()
    print(f"\nProfile data: {json.dumps(profile, indent=2)[:500]}")
else:
    print(f"\nProfile API: {r4.status_code} - no profile found (wallet never used Polymarket)")
