import os
import json
import math
import urllib.request
import urllib.parse
import urllib.error
from datetime import datetime
from zoneinfo import ZoneInfo

TOKEN = os.environ["TELEGRAM_BOT_TOKEN"].strip()
CHAT_ID = os.environ["TELEGRAM_CHAT_ID"].strip()

NANTES_LAT = 47.2184
NANTES_LON = -1.5536
RAYON_KM = 80

FICHIER_ETAT = "beluga_state.json"

TYPES_BELUGA = {
    "A337": "Airbus Beluga XL",
    "A3ST": "Airbus Beluga ST"
}


# ==========================================
# CALCUL DE LA DISTANCE
# ==========================================

def distance_km(lat, lon):
    dlat = math.radians(lat - NANTES_LAT)
    dlon = math.radians(lon - NANTES_LON)

    a = (
        math.sin(dlat / 2) ** 2
        + math.cos(math.radians(NANTES_LAT))
        * math.cos(math.radians(lat))
        * math.sin(dlon / 2) ** 2
    )

    return 6371 * 2 * math.asin(math.sqrt(min(1, a)))


# ==========================================
# REQUETES API
# ==========================================

def api_json(url, timeout=15):
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "BelugaNantesAlert/1.0",
            "Accept": "application/json"
        }
    )

    with urllib.request.urlopen(
        request, timeout=timeout
    ) as response:
        return json.load(response)


# ==========================================
# DEPART ET DESTINATION
# ==========================================

def obtenir_itineraire(vol):
    if not vol or vol == "Inconnu":
        return "Non renseigné", "Non renseignée"

    try:
        callsign = urllib.parse.quote(
            vol.strip().upper(),
            safe=""
        )

        url = f"https://api.adsbdb.com/v0/callsign/{callsign}"

        data = api_json(url, timeout=5)

        route = (
            data.get("response", {}).get("flightroute")
            or {}
        )

        def aeroport(info):
            if not info:
                return "Non renseigné"

            ville = (
                info.get("municipality")
                or info.get("name")
                or "Inconnu"
            )

            pays = info.get("country_name") or ""

            code = (
                info.get("iata_code")
                or info.get("icao_code")
                or "?"
            )

            if pays:
                return f"{ville}, {pays} ({code})"

            return f"{ville} ({code})"

        return (
            aeroport(route.get("origin")),
            aeroport(route.get("destination"))
        )

    except Exception as error:
        print(
            f"Itinéraire indisponible pour {vol} : "
            f"{type(error).__name__}"
        )

        return "Non renseigné", "Non renseignée"


# ==========================================
# NOTIFICATIONS TELEGRAM
# ==========================================

def envoyer_telegram(message):
    url = f"https://api.telegram.org/bot{TOKEN}/sendMessage"

    data = urllib.parse.urlencode({
        "chat_id": CHAT_ID,
        "text": message,
        "disable_web_page_preview": "true"
    }).encode()

    with urllib.request.urlopen(
        url, data=data, timeout=30
    ) as response:
        resultat = json.load(response)

    if not resultat.get("ok"):
        raise RuntimeError("Erreur Telegram")

    return resultat


# ==========================================
# RECUPERATION DES AVIONS
# ==========================================

def recuperer_avions():
    rayon_nm = math.ceil(RAYON_KM / 1.852) + 2

    sources = [
        (
            "ADSB.lol",
            f"https://api.adsb.lol/v2/point/"
            f"{NANTES_LAT}/{NANTES_LON}/{rayon_nm}"
        ),
        (
            "Airplanes.live",
            f"https://api.airplanes.live/v2/point/"
            f"{NANTES_LAT}/{NANTES_LON}/{rayon_nm}"
        )
    ]

    erreurs = []

    for nom, url in sources:
        try:
            donnees = api_json(url, timeout=20)

            avions = donnees.get("ac")

            if isinstance(avions, list):
                print(
                    f"{nom} : {len(avions)} avions récupérés."
                )

                return avions

            erreurs.append(f"{nom} : format invalide")

        except urllib.error.HTTPError as error:
            erreurs.append(f"{nom} : HTTP {error.code}")

        except urllib.error.URLError as error:
            erreurs.append(f"{nom} : {error.reason}")

        except Exception as error:
            erreurs.append(
                f"{nom} : {type(error).__name__}"
            )

    raise RuntimeError(" / ".join(erreurs))


# ==========================================
# PROGRAMME PRINCIPAL
# ==========================================

def main():

    if os.environ.get("TEST_TELEGRAM") == "true":
        envoyer_telegram(
            "✅ Ton système d'alerte Beluga Nantes fonctionne !"
        )
        return

    if os.path.exists(FICHIER_ETAT):
        with open(
            FICHIER_ETAT, "r", encoding="utf-8"
        ) as fichier:
            anciens_avions = set(json.load(fichier))
    else:
        anciens_avions = set()

    avions = recuperer_avions()

    avions_actuels = set()

    for avion in avions:

        type_avion = avion.get("t")

        if type_avion not in TYPES_BELUGA:
            continue

        lat = avion.get("lat")
        lon = avion.get("lon")
        identifiant = avion.get("hex")

        if not isinstance(lat, (int, float)):
            continue

        if not isinstance(lon, (int, float)):
            continue

        if not identifiant:
            continue

        if (avion.get("seen_pos") or 0) > 60:
            continue

        distance = distance_km(lat, lon)

        print(
            f"Beluga détecté : {identifiant}, "
            f"distance : {distance:.1f} km"
        )

        if distance > RAYON_KM:
            continue

        if identifiant in avions_actuels:
            continue

        avions_actuels.add(identifiant)

        # Evite les notifications répétées
        if identifiant in anciens_avions:
            print("Beluga déjà signalé.")
            continue

        # Immatriculation et numéro de vol

        immatriculation = (
            avion.get("r") or "Inconnue"
        )

        vol = (
            (avion.get("flight") or "").strip()
            or "Inconnu"
        )

        # Départ et destination

        depart, destination = obtenir_itineraire(vol)

        # Altitude et distance réelle estimée

        altitude_brute = avion.get("alt_baro")

        if isinstance(altitude_brute, (int, float)):

            altitude_metres = altitude_brute * 0.3048

            altitude = f"{round(altitude_metres)} m"

            altitude_km = altitude_metres / 1000

            distance_reelle = math.sqrt(
                distance ** 2 + altitude_km ** 2
            )

            distance_reelle = f"{distance_reelle:.1f} km"

        elif altitude_brute == "ground":

            altitude = "Au sol"

            distance_reelle = f"{distance:.1f} km"

        else:

            altitude = "Inconnue"

            distance_reelle = "Inconnue"

        # Vitesse

        vitesse = avion.get("gs")

        if isinstance(vitesse, (int, float)):
            vitesse = f"{round(vitesse * 1.852)} km/h"
        else:
            vitesse = "Inconnue"

        # Direction

        directions = [
            "Nord",
            "Nord-Est",
            "Est",
            "Sud-Est",
            "Sud",
            "Sud-Ouest",
            "Ouest",
            "Nord-Ouest"
        ]

        track = avion.get("track")

        if isinstance(track, (int, float)):
            direction = directions[round(track / 45) % 8]
        else:
            direction = "Inconnue"

        # Heure française

        heure = datetime.now(
            ZoneInfo("Europe/Paris")
        ).strftime("%H:%M")

        # Message Telegram

        message = (
            "🚨 ALERTE BELUGA NANTES 🚨\n\n"

            f"✈️ {TYPES_BELUGA[type_avion]}\n"
            "🏢 Compagnie : Airbus Transport International\n"
            f"🛩 Immatriculation : {immatriculation}\n"
            f"🔎 Vol : {vol}\n\n"

            f"🛫 Départ : {depart}\n"
            f"🛬 Destination : {destination}\n\n"

            f"📍 Distance au sol : {distance:.1f} km\n"
            f"📐 Distance réelle estimée : {distance_reelle}\n"
            f"📏 Altitude : {altitude}\n"
            f"💨 Vitesse : {vitesse}\n"
            f"🧭 Direction : {direction}\n"
            f"🕒 Heure : {heure}\n\n"

            f"Un Beluga est à moins de {RAYON_KM} km de Nantes !\n\n"

            f"🗺 https://globe.adsb.lol/?icao={identifiant}"
        )

        envoyer_telegram(message)

        print("Notification Telegram envoyée.")

    # Sauvegarde des Beluga déjà signalés

    with open(
        FICHIER_ETAT, "w", encoding="utf-8"
    ) as fichier:
        json.dump(sorted(avions_actuels), fichier)

    print(
        f"Vérification terminée : "
        f"{len(avions_actuels)} Beluga détecté(s)."
    )


if __name__ == "__main__":
    main()
