import os, re, json, requests
from datetime import date
from playwright.sync_api import sync_playwright

# ---------- Réglages ----------
URL = "https://progenda.be/calendars/docteur-heffinck-nathalie-ophtalmologue-braine-le-comte?locale=fr"
NTFY = os.environ.get("NTFY_URL", "https://ntfy.sh/mon-sujet-secret-123")
LIMITE = date(2027, 9, 1)          # alerte si un créneau est AVANT cette date
ETAT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "etat.json")
DEBUG = os.environ.get("DEBUG", "0") == "1"
SIGNE_DE_VIE_JOURS = 7             # message "le bot tourne" tous les X jours (0 = jamais)
# ------------------------------

MOIS = {"janvier": 1, "février": 2, "fevrier": 2, "mars": 3, "avril": 4, "mai": 5,
        "juin": 6, "juillet": 7, "août": 8, "aout": 8, "septembre": 9,
        "octobre": 10, "novembre": 11, "décembre": 12, "decembre": 12,
        # abréviations
        "janv": 1, "févr": 2, "fevr": 2, "avr": 4, "juil": 7, "sept": 9,
        "oct": 10, "nov": 11, "déc": 12, "dec": 12}


def notifier(titre, message):
    requests.post(NTFY, data=message.encode("utf-8"),
                  headers={"Title": titre.encode("utf-8")}, timeout=10)


def charger_etat():
    try:
        with open(ETAT, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def sauver_etat(etat):
    with open(ETAT, "w", encoding="utf-8") as f:
        json.dump(etat, f)


def extraire_dates(texte):
    today = date.today()
    trouvees = set()
    for j, m, a in re.findall(r"(\d{1,2})/(\d{1,2})/(\d{4})", texte):
        try:
            trouvees.add(date(int(a), int(m), int(j)))
        except ValueError:
            pass
    noms = "|".join(sorted(MOIS, key=len, reverse=True))
    motif = r"(\d{1,2})\s+(" + noms + r")(?![a-zéèûôà])\.?(?:\s+(\d{4}))?"
    for j, mois, a in re.findall(motif, texte, re.I):
        m = MOIS[mois.lower()]
        try:
            if a:
                d = date(int(a), m, int(j))
            else:
                d = date(today.year, m, int(j))
                if d < today:
                    d = date(today.year + 1, m, int(j))
            trouvees.add(d)
        except ValueError:
            pass
    return sorted(d for d in trouvees if d >= today)


def lire_page():
    with sync_playwright() as p:
        nav = p.chromium.launch(headless=True)
        page = nav.new_page()
        page.goto(URL, timeout=30000)
        # exact=True : évite de cliquer sur "une consultation = une personne"
        page.get_by_text("Consultation", exact=True).click()
        try:
            page.wait_for_selector("text=prochaines disponibilités", timeout=15000)
        except Exception:
            page.wait_for_timeout(3000)
        texte = page.inner_text("body")
        nav.close()
    # Ne garder que le bloc "Réservation express" (évite la date de l'horaire)
    if "Réservation express" in texte:
        texte = texte.split("Réservation express")[-1]
    return texte


def main():
    etat = charger_etat()
    aujourdhui = str(date.today())

    try:
        texte = lire_page()
    except Exception as e:
        # Prévient une seule fois par jour si le script ne marche plus
        if etat.get("derniere_erreur") != aujourdhui:
            notifier("Bot RDV : erreur", f"Le script a échoué : {str(e)[:200]}")
            etat["derniere_erreur"] = aujourdhui
            sauver_etat(etat)
        print("Erreur :", e)
        return

    if DEBUG:
        print(texte)

    dates = extraire_dates(texte)
    if DEBUG:
        print("Dates trouvées :", dates)

    if dates:
        premiere = dates[0]
        if premiere < LIMITE and etat.get("derniere_date") != str(premiere):
            notifier("Ophtalmo : créneau plus tôt",
                     f"RDV dispo le {premiere.strftime('%d/%m/%Y')} ! Réserve vite.")
            etat["derniere_date"] = str(premiere)
            sauver_etat(etat)

    # Signe de vie périodique
    if SIGNE_DE_VIE_JOURS:
        dernier = etat.get("dernier_signe")
        if not dernier or (date.today() - date.fromisoformat(dernier)).days >= SIGNE_DE_VIE_JOURS:
            prochaine = dates[0].strftime("%d/%m/%Y") if dates else "aucune date lue"
            notifier("Bot RDV : toujours actif", f"Première date vue : {prochaine}")
            etat["dernier_signe"] = aujourdhui
            sauver_etat(etat)


if __name__ == "__main__":
    main()
