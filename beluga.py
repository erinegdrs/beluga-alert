import os
import json
import math
import urllib.request
import urllib.parse
from datetime import datetime
from zoneinfo import ZoneInfo

TOKEN = os.environ["TELEGRAM_BOT_TOKEN"].strip()
CHAT_ID = os.environ["TELEGRAM_CHAT_ID"].strip()

NANTES_LAT = 47.2184
NANTES_LON = -1.5536
RAYON_KM = 20

FICHIER_ETAT = "beluga_state.json"

TYPES_BELUGA = {
    "A337": "Airbus Beluga XL",
    "A3ST": "Airbus Beluga ST"
}


def distance_km(lat, lon):
    dlat = math.radians(lat - NANTES_LAT)
    dlon = math.radians(lon - NANTES_LON)

    a = (
        math.sin(dlat / 2) ** 2
        + math.cos(math.radians(NANTES_LAT))
        * math.cos(math.radians(lat))
        * math.sin(dlon / 2) ** 2
    )

    return 6371 * 2 * math.asin(math.sqrt(a))


def envoyer_telegram(message):
    url = f"https://api.telegram.org/bot{TOKEN}/sendMessage"

    data = urllib.parse.urlencode({
        "chat_id": CHAT_ID,
        "text": message
    }).encode()

    with urllib.request.urlopen(url, data=data, timeout=30) as response:
        return json.load(response)


if os.environ.get("TEST_TELEGRAM") == "true":
    envoyer_telegram(
        "✅ Ton système d'alerte Beluga Nantes fonctionne !"
    )
    exit(0)


if os.path.exists(FICHIER_ETAT):
    with open(FICHIER_ETAT, "r") as fichier:
        anciens_avions = set(json.load(fichier))
else:
    anciens_avions = set()


url = (
    "https://api.adsb.lol/v2/point/"
    f"{NANTES_LAT}/{NANTES_LON}/35"
)

request = urllib.request.Request(
    url,
    headers={"User-Agent": "BelugaNantesAlert/1.0"}
)

with urllib.request.urlopen(request, timeout=30) as response:
    donnees = json.load(response)


avions_actuels = set()

for avion in donnees.get("ac", []):

    type_avion = avion.get("t")

    if type_avion not in TYPES_BELUGA:
        continue

    lat = avion.get("lat")
    lon = avion.get("lon")
    identifiant = avion.get("hex")

    if lat is None or lon is None or not identifiant:
        continue

    distance = distance_km(lat, lon)

    if distance > RAYON_KM:
        continue

    avions_actuels.add(identifiant)

    if identifiant in anciens_avions:
        continue

    altitude = avion.get("alt_baro")

    if isinstance(altitude, (int, float)):
        altitude = f"{round(altitude * 0.3048)} m"
    elif altitude == "ground":
        altitude = "Au sol"
    else:
        altitude = "Inconnue"

    heure = datetime.now(
        ZoneInfo("Europe/Paris")
    ).strftime("%H:%M")

    immatriculation = avion.get("r") or "Inconnue"
    vol = (avion.get("flight") or "").strip() or "Inconnu"

    message = (
        "🚨 ALERTE BELUGA NANTES 🚨\n\n"
        f"✈️ {TYPES_BELUGA[type_avion]}\n"
        f"📍 Distance de Nantes : {distance:.1f} km\n"
        f"📏 Altitude : {altitude}\n"
        f"🛩 Immatriculation : {immatriculation}\n"
        f"🔎 Vol : {vol}\n"
        f"🕒 Heure : {heure}\n\n"
        "Un Beluga est dans la zone de Nantes !\n\n"
        f"🗺 https://globe.adsb.lol/?icao={identifiant}"
    )

    envoyer_telegram(message)


with open(FICHIER_ETAT, "w") as fichier:
    json.dump(sorted(avions_actuels), fichier)

print(f"Vérification terminée : {len(avions_actuels)} Beluga détecté(s).")
