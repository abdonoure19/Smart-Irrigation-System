"""
Génère la présentation de soutenance : docs/presentation_smart_irrigation.pptx

    python docs/generate_presentation.py

9 diapositives (≈ 5 min) alignées sur les 4 chapitres du module IoT (S9 / UEF2),
schémas en formes PowerPoint natives, cadres réservés aux captures d'écran
(diapositives 7 et 8) et notes de l'orateur sur chaque diapositive.
Dépendance : python-pptx.
"""

from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.dml import MSO_LINE
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "presentation_smart_irrigation.pptx"
LOGO = ROOT / "django_app" / "irrigation" / "static" / "irrigation" / "icons" / "icon-512.png"
CAPTURES = ROOT / "captures"
SCRIPT_MD = ROOT / "docs" / "TEXTE_PRESENTATION.md"

# ------------------------------------------------------------------ texte oral (≈ 5 min au total)
# Source unique : écrit dans les notes de l'orateur de chaque diapo ET dans docs/TEXTE_PRESENTATION.md.
SPEECH = {
    1: ("Titre", 20, "projet · 5 parcelles · plan",
        "Bonjour à tous. Je vous présente Smart Irrigation System : un système IoT qui automatise "
        "l'irrigation de cinq parcelles agricoles. Je vais suivre la méthodologie IoT du cours : le besoin, "
        "l'architecture, la conception, le réseau, l'application, puis une démonstration en direct."),
    2: ("Problématique et objectifs", 35, "5 cultures · 5 seuils · eau · climat · pilotage · sécurité",
        "Le point de départ est simple : chaque culture a ses propres besoins en eau. Les tomates demandent "
        "au moins 40 % d'humidité du sol, les carottes 30 %, les fraises 50 %. Un réglage unique gaspillerait "
        "de l'eau, d'où cinq zones indépendantes. J'ai fixé quatre objectifs : économiser l'eau, avec un "
        "volume estimé par V égale Q fois t ; surveiller le climat avec un capteur DHT22 ; piloter les pompes "
        "à distance, en automatique ou en manuel ; et garantir la sécurité grâce à des coupures automatiques "
        "et des alertes."),
    3: ("Architecture IoT", 45, "7 composants · de bas en haut · pile Wi-Fi → MQTT / HTTP",
        "Voici l'architecture, construite sur les sept composants d'un système IoT. On la lit de bas en haut. "
        "D'abord les objets : l'ESP32, cinq capteurs d'humidité du sol, un DHT22 et cinq pompes. Ensuite les "
        "ressources : le firmware MicroPython et les topics MQTT. Le contrôleur de service fait le lien entre "
        "l'ESP32 et le serveur. Les données sont stockées dans SQLite, exposées par une API JSON, puis "
        "traitées par le composant d'analyse : hystérésis, alertes et calcul du volume. Tout en haut, "
        "l'application Django. À droite, la pile protocolaire : Wi-Fi, IP, TCP, puis MQTT côté objets et "
        "HTTP côté web."),
    4: ("Hystérésis et sécurité", 45, "3 états · min → ON · cible → OFF · cmd_id · OFFLINE · durée max",
        "Le cœur de la logique est une hystérésis à trois états. Sous le seuil minimal, la zone est critique "
        "et la pompe s'allume. Au-dessus du seuil cible, elle est normale et la pompe s'arrête. Entre les "
        "deux, on garde l'état actuel : c'est ce qui évite que la pompe s'allume et s'éteigne sans arrêt. "
        "Pour les tomates, on arrose à 40 % et on s'arrête à 55 %. La sécurité est intégrée partout : chaque "
        "commande doit être confirmée par l'ESP32 en 10 secondes, un chien de garde coupe tout si l'ESP32 "
        "passe hors ligne, et une pompe ne dépasse jamais sa durée maximale."),
    5: ("Réseau et flux MQTT", 40, "publish / subscribe · HiveMQ · pont · 4 topics · QoS 1",
        "Côté réseau, j'utilise le modèle publish / subscribe de MQTT. L'ESP32 simulé dans Wokwi ne peut "
        "joindre qu'un broker public : il publie donc sur HiveMQ, et un pont relaie les messages jusqu'à "
        "Django, qui les reçoit avec paho-mqtt. Quatre topics suffisent : la télémétrie toutes les "
        "5 secondes, le statut en ligne ou hors ligne grâce au Last Will, les commandes envoyées aux pompes, "
        "et l'état réel qui confirme chaque commande. Les messages importants utilisent la QoS 1 pour "
        "garantir leur livraison."),
    6: ("Application Django (MVT)", 40, "Models 5 tables · Views 9 API · rôles · Templates 4 écrans",
        "L'application web suit l'architecture MVT de Django. Les Models décrivent cinq tables SQLite : "
        "zones, appareil, mesures, irrigations et alertes. Les Views exposent neuf points d'API en JSON, "
        "appliquent l'hystérésis et contrôlent les droits : l'administrateur configure, l'agriculteur pilote "
        "les zones. Les Templates affichent quatre écrans rafraîchis toutes les trois secondes, avec des "
        "graphiques Chart.js. Et l'application s'installe sur téléphone comme une PWA."),
    7: ("Simulation Wokwi", 30, "ESP32 · 5 potentiomètres · DHT22 · 5 LED · MicroPython",
        "Pour le matériel, j'ai simulé le montage dans Wokwi : un ESP32, cinq potentiomètres qui jouent le "
        "rôle des capteurs d'humidité du sol, un DHT22 pour la température et l'humidité de l'air, et cinq "
        "LED qui représentent les pompes des zones Z01 à Z05. Le programme MicroPython lit les capteurs, "
        "publie les mesures en MQTT et exécute les commandes reçues."),
    8: ("Interface web", 35, "dashboard · pilotage · arrêt d'urgence · historique",
        "Voici l'application. Le dashboard donne une vue d'ensemble en temps réel : l'état de l'ESP32, les "
        "pompes actives, les zones critiques, l'eau consommée et les dernières alertes. L'écran de gestion "
        "passe chaque zone en automatique ou en manuel, allume ou éteint une pompe, et l'arrêt d'urgence "
        "coupe tout. Enfin, l'historique montre l'humidité sur plusieurs jours et la consommation d'eau."),
    9: ("Passage à la démonstration", 10, "Wokwi puis Django",
        "Je vous propose maintenant de voir tout cela en fonctionnement : d'abord la simulation Wokwi, puis "
        "l'application Django en direct."),
}


def notes_for(n):
    title, secs, keys, speech = SPEECH[n]
    return f"Durée : {secs} s  ·  Mots-clés : {keys}\n\n{speech}"


def write_script_md():
    total = sum(v[1] for v in SPEECH.values())
    words = sum(len(v[3].split()) for v in SPEECH.values())
    lines = ["# Texte de la présentation — Smart Irrigation System", "",
             f"Durée visée : **{total // 60} min {total % 60:02d} s** pour les 9 diapos "
             f"(≈ {words} mots, débit calme d'environ 135 mots/min), puis la démonstration en direct.", "",
             "Le même texte est dans les notes de l'orateur du fichier PowerPoint : en mode Présentateur "
             "(Alt + F5), il s'affiche sous la diapo sur votre écran, pas sur le projecteur.", "",
             "| Diapo | Sujet | Durée | Repère cumulé |", "|---|---|---|---|"]
    acc = 0
    for n, (title, secs, _, _) in SPEECH.items():
        acc += secs
        lines.append(f"| {n} | {title} | {secs} s | {acc // 60}:{acc % 60:02d} |")
    for n, (title, secs, keys, speech) in SPEECH.items():
        lines += ["", f"## Diapo {n} — {title} ({secs} s)", "", f"*Mots-clés : {keys}*", "", speech]
    lines += ["", "---", "", "Fichier généré par `docs/generate_presentation.py` : modifier le texte dans le "
              "dictionnaire `SPEECH` du script, puis relancer `python docs/generate_presentation.py`.", ""]
    SCRIPT_MD.write_text("\n".join(lines), encoding="utf-8")

# ------------------------------------------------------------------ palette
FOREST = RGBColor(0x1B, 0x43, 0x32)
SAGE = RGBColor(0x2D, 0x6A, 0x4F)
MINT = RGBColor(0xD8, 0xF3, 0xDC)
MINT_TXT = RGBColor(0xB7, 0xE4, 0xC7)
BG = RGBColor(0xF8, 0xFA, 0xFC)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
BLUE = RGBColor(0x02, 0x84, 0xC7)
BLUE_LT = RGBColor(0xE0, 0xF2, 0xFE)
INK = RGBColor(0x0F, 0x17, 0x2A)
MUTED = RGBColor(0x64, 0x74, 0x8B)
LINE = RGBColor(0xE2, 0xE8, 0xF0)
RED = RGBColor(0xC0, 0x39, 0x2B)
RED_LT = RGBColor(0xFD, 0xEC, 0xEA)
AMBER = RGBColor(0xB9, 0x77, 0x0E)
AMBER_LT = RGBColor(0xFE, 0xF3, 0xC7)
GREEN_LT = RGBColor(0xE3, 0xF4, 0xEA)
FONT = "Calibri"
TOTAL = 9

prs = Presentation()
prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
BLANK = prs.slide_layouts[6]


# ------------------------------------------------------------------ helpers
def shape(slide, kind, x, y, w, h, fill=None, line=None, radius=None, name=None, dash=False, lw=1.0):
    s = slide.shapes.add_shape(kind, Inches(x), Inches(y), Inches(w), Inches(h))
    s.shadow.inherit = False
    if fill is None:
        s.fill.background()
    else:
        s.fill.solid()
        s.fill.fore_color.rgb = fill
    if line is None:
        s.line.fill.background()
    else:
        s.line.color.rgb = line
        s.line.width = Pt(lw)
        if dash:
            s.line.dash_style = MSO_LINE.DASH
    if radius is not None and kind == MSO_SHAPE.ROUNDED_RECTANGLE:
        s.adjustments[0] = radius
    if name:
        s.name = name
    return s


def card(slide, x, y, w, h, fill=WHITE, line=LINE, radius=0.08, **kw):
    return shape(slide, MSO_SHAPE.ROUNDED_RECTANGLE, x, y, w, h, fill, line, radius, **kw)


def write(target, paras, size=14, color=INK, bold=False, align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP,
          margin=0.0, space_after=0, italic=False):
    """paras : str | liste de str | liste de listes de (texte, {options}) ."""
    tf = target.text_frame
    tf.clear()
    tf.word_wrap = True
    tf.auto_size = None
    tf.vertical_anchor = anchor
    for side in ("margin_left", "margin_right", "margin_top", "margin_bottom"):
        setattr(tf, side, Inches(margin))
    if isinstance(paras, str):
        paras = [paras]
    for i, para in enumerate(paras):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        p.space_after = Pt(space_after)
        runs = [(para, {})] if isinstance(para, str) else para
        for text, opt in runs:
            r = p.add_run()
            r.text = text
            f = r.font
            f.name = FONT
            f.size = Pt(opt.get("size", size))
            f.bold = opt.get("bold", bold)
            f.italic = opt.get("italic", italic)
            f.color.rgb = opt.get("color", color)
    return target


def text(slide, x, y, w, h, paras, **kw):
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    return write(tb, paras, **kw)


def badge(slide, x, y, d, label, fill=SAGE, color=WHITE, size=14):
    c = shape(slide, MSO_SHAPE.OVAL, x, y, d, d, fill)
    write(c, label, size=size, color=color, bold=True, align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
    return c


def glyph(slide, kind, x, y, d=0.62, fill=SAGE):
    """Pictogramme : forme native blanche dans un cercle coloré (motif du document)."""
    shape(slide, MSO_SHAPE.OVAL, x, y, d, d, fill)
    g = d * 0.5
    ico = shape(slide, kind, x + (d - g) / 2, y + (d - g) / 2, g, g, WHITE)
    if kind == MSO_SHAPE.TEAR:
        ico.rotation = -45                          # pointe de la goutte vers le haut


def arrow(slide, kind, x, y, w, h, fill=MUTED):
    return shape(slide, kind, x, y, w, h, fill)


def base(n, kicker, title):
    """kicker : chapitre du programme, gardé dans le code comme repère mais non affiché."""
    s = prs.slides.add_slide(BLANK)
    s.background.fill.solid()
    s.background.fill.fore_color.rgb = BG
    text(s, 0.6, 0.55, 12.1, 0.75, title, size=30, color=FOREST, bold=True, anchor=MSO_ANCHOR.MIDDLE)
    text(s, 0.6, 7.0, 8, 0.3, "Smart Irrigation System · BENMOSTEFA Abdennour", size=10, color=MUTED)
    text(s, 11.2, 7.0, 1.53, 0.3, f"{n} / {TOTAL}", size=10, color=MUTED, align=PP_ALIGN.RIGHT)
    s.notes_slide.notes_text_frame.text = notes_for(n)
    return s


def ratio(filename):
    """Largeur / hauteur de la capture (None si le fichier n'existe pas)."""
    path = CAPTURES / filename
    if not path.exists():
        return None
    with Image.open(path) as im:
        return im.width / im.height


def capture(slide, filename, x, y, w, h, what, name):
    """Insère captures/<filename> ajustée dans la boîte (sans déformation), bordure fine.
    Si la capture est absente, un cadre « à insérer » est dessiné à la place."""
    r = ratio(filename)
    if r is None:
        f = card(slide, x, y, w, h, WHITE, SAGE, 0.04, name=name, dash=True, lw=1.5)
        write(f, [[("Capture d'écran à insérer", {"bold": True, "color": SAGE, "size": 14})],
                  [(what, {"color": MUTED, "size": 12})]],
              align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE, margin=0.25, space_after=4)
        return f
    pw, ph = (w, w / r) if w / r <= h else (h * r, h)
    pic = slide.shapes.add_picture(str(CAPTURES / filename), Inches(x + (w - pw) / 2), Inches(y + (h - ph) / 2),
                                   Inches(pw), Inches(ph))
    pic.line.color.rgb = LINE
    pic.line.width = Pt(1)
    pic.name = name
    pic._element.nvPicPr.cNvPr.set("descr", what)          # texte alternatif
    return pic


def caption(slide, x, y, w, n, head, sub, head_size=15, sub_size=12):
    badge(slide, x, y + 0.04, 0.38, str(n), SAGE, WHITE, 12)
    text(slide, x + 0.5, y, w - 0.5, 0.6, [[(head, {"bold": True, "color": FOREST, "size": head_size})],
                                           [(sub, {})]], size=sub_size, color=INK, space_after=1)


# =========================================================== 1. Titre
s = prs.slides.add_slide(BLANK)
s.background.fill.solid()
s.background.fill.fore_color.rgb = FOREST
pill = card(s, 0.8, 1.15, 3.6, 0.4, SAGE, None, 0.5)
write(pill, "Mini-projet IoT · S9 · UEF2", size=13, color=WHITE, bold=True, align=PP_ALIGN.CENTER,
      anchor=MSO_ANCHOR.MIDDLE)
text(s, 0.8, 1.85, 8.2, 2.3, "Smart Irrigation System : conception et développement d'une solution IoT multi-zones",
     size=38, color=WHITE, bold=True, anchor=MSO_ANCHOR.TOP)
text(s, 0.8, 4.2, 8.2, 0.8, "Application de la méthodologie IoT (chapitres 1 à 4 — semestre S9 / UEF2)",
     size=18, color=MINT_TXT)
text(s, 0.8, 5.55, 8.2, 0.9, [
    [("Réalisé par ", {"color": MINT_TXT}), ("BENMOSTEFA ABDENNOUR", {"bold": True})],
    [("5e année ING Génie Logiciel · Année universitaire 2026 / 2027", {"color": MINT_TXT})],
], size=15, color=WHITE, space_after=4)
s.shapes.add_picture(str(LOGO), Inches(9.45), Inches(1.7), Inches(3.3), Inches(3.3))
text(s, 9.45, 5.15, 3.3, 0.4, "5 zones · ESP32 · MQTT · Django", size=13, color=MINT_TXT, align=PP_ALIGN.CENTER)
s.notes_slide.notes_text_frame.text = notes_for(1)

# =========================================================== 2. Problématique
s = base(2, "Chapitre 1 · §3.2.1 Besoin", "Problématique et objectifs")
text(s, 0.6, 1.62, 12, 0.4, [[("Besoin : ", {"bold": True, "color": FOREST}),
                              ("automatiser l'arrosage de 5 parcelles aux besoins hydriques distincts", {})]],
     size=16, color=INK)
zones = [("Z01", "Tomates", 40), ("Z02", "Pommes de terre", 35), ("Z03", "Poivrons", 45),
         ("Z04", "Carottes", 30), ("Z05", "Fraises", 50)]
for i, (code, crop, mn) in enumerate(zones):
    x = 0.6 + i * 2.45
    card(s, x, 2.2, 2.2, 1.95)
    badge(s, x + 0.2, 2.38, 0.55, code, FOREST, MINT_TXT, 12)
    text(s, x + 0.85, 2.38, 1.3, 0.55, crop, size=13, bold=True, anchor=MSO_ANCHOR.MIDDLE)
    text(s, x + 0.2, 3.0, 1.9, 0.7, f"{mn} %", size=34, bold=True, color=SAGE)
    text(s, x + 0.2, 3.68, 1.9, 0.35, "seuil minimal d'humidité", size=11, color=MUTED)
objs = [(MSO_SHAPE.TEAR, "Économie d'eau", [("Irrigation ciblée · ", {}), ("V = Q × t", {"italic": True, "bold": True})]),
        (MSO_SHAPE.SUN, "Supervision du climat", [("Température et humidité de l'air (DHT22)", {})]),
        (MSO_SHAPE.CIRCULAR_ARROW, "Pilotage à distance", [("Modes AUTO / MANUAL, pompes ON / OFF", {})]),
        (MSO_SHAPE.OCTAGON, "Sécurité opérationnelle", [("Coupures automatiques et alertes", {})])]
for i, (kind, head, body) in enumerate(objs):
    x = 0.6 + i * 3.075
    card(s, x, 4.55, 2.85, 2.1, WHITE)
    glyph(s, kind, x + 0.25, 4.78, 0.62, BLUE if i == 0 else SAGE)
    text(s, x + 0.25, 5.55, 2.4, 0.4, head, size=15, bold=True, color=FOREST)
    text(s, x + 0.25, 5.95, 2.4, 0.6, [body], size=13, color=INK)

# =========================================================== 3. 7 composants
s = base(3, "Chapitres 2 & 3.1 · Composants et protocoles", "Architecture IoT : 7 composants et pile protocolaire")
comps = [("Objets IoT", "ESP32 · 5 capteurs de sol (ADC1) · DHT22 · 5 pompes (LED)"),
         ("Ressources", "Firmware MicroPython · topics MQTT"),
         ("Contrôleur de service", "Mosquitto + pont HiveMQ · paho-mqtt (run_mqtt)"),
         ("Base de données", "SQLite · 5 tables"),
         ("Web service", "API REST / JSON · CSRF"),
         ("Composant d'analyse", "Hystérésis · alertes · V = Q × t"),
         ("Application IoT", "Templates Django · Chart.js · PWA")]
top, row_h, gap = 1.62, 0.64, 0.09
for i, (head, detail) in enumerate(comps):
    level = 6 - i                                   # n° 1 en bas, n° 7 en haut
    y = top + level * (row_h + gap)
    hl = i in (2, 5)                                # contrôleur et analyse : cœur du système
    card(s, 0.6, y, 8.0, row_h, MINT if hl else WHITE, None if hl else LINE, 0.2)
    badge(s, 0.75, y + 0.1, 0.44, str(i + 1), FOREST if hl else SAGE, WHITE, 13)
    text(s, 1.35, y, 2.6, row_h, head, size=15, bold=True, color=FOREST, anchor=MSO_ANCHOR.MIDDLE)
    text(s, 4.0, y, 4.5, row_h, detail, size=13, color=INK, anchor=MSO_ANCHOR.MIDDLE)
# pile protocolaire
card(s, 9.0, 1.62, 3.73, 5.05, WHITE)
text(s, 9.25, 1.8, 3.3, 0.4, "Pile protocolaire", size=15, bold=True, color=FOREST)
layers = [(2.35, [("MQTT", "QoS 0 / 1 · LWT · Retained", BLUE), ("HTTP", "REST · JSON", SAGE)]),
          (3.75, [("TCP", "Transport fiable", None)]),
          (4.65, [("IPv4", "Réseau", None)]),
          (5.55, [("Wi-Fi IEEE 802.11", "Liaison et physique", None)])]
for y, items in layers:
    if len(items) == 2:
        for j, (name, sub, col) in enumerate(items):
            b = card(s, 9.25 + j * 1.67, y, 1.58, 1.25, col, None, 0.1)
            write(b, [[(name, {"bold": True, "size": 17})], [(sub, {"size": 11})]], color=WHITE,
                  align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE, margin=0.06, space_after=2)
    else:
        name, sub, _ = items[0]
        b = card(s, 9.25, y, 3.25, 0.78, FOREST, None, 0.12)
        write(b, [[(name, {"bold": True, "size": 15})], [(sub, {"size": 11, "color": MINT_TXT})]], color=WHITE,
              align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE, margin=0.04)

# =========================================================== 4. Hystérésis
s = base(4, "Chapitres 2.7 & 3.2 · Conception logique", "Conception logique : hystérésis et sécurité")
text(s, 0.6, 1.62, 6, 0.4, "Modèle de processus : hystérésis à 3 états", size=16, bold=True, color=FOREST)
gx, gy, gw = 0.75, 2.2, 0.55
bands = [("NORMAL", "≥ seuil cible", "Pompe OFF", SAGE, GREEN_LT),
         ("MONITORING", "entre min et cible", "État maintenu", AMBER, AMBER_LT),
         ("CRITICAL", "≤ seuil min", "Pompe ON", RED, RED_LT)]
band_h = 1.32
for i, (state, cond, action, col, lt) in enumerate(bands):
    y = gy + i * band_h
    shape(s, MSO_SHAPE.RECTANGLE, gx, y, gw, band_h, col)
    ry = y + (band_h - 0.82) / 2
    st = card(s, 1.55, ry, 2.35, 0.82, lt, None, 0.15)
    write(st, [[(state, {"bold": True, "color": col, "size": 15})], [(cond, {"size": 12})]], color=INK,
          anchor=MSO_ANCHOR.MIDDLE, margin=0.15)
    arrow(s, MSO_SHAPE.RIGHT_ARROW, 4.05, ry + 0.25, 0.5, 0.32, col)
    act = card(s, 4.7, ry, 1.75, 0.82, col, None, 0.15)
    write(act, action, size=15, bold=True, color=WHITE, align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
for i, label in ((1, "seuil cible"), (2, "seuil min")):
    y = gy + i * band_h
    shape(s, MSO_SHAPE.RECTANGLE, gx - 0.1, y - 0.015, gw + 0.2, 0.03, INK)
text(s, 0.6, 6.45, 6, 0.35, [[("Exemple Z01 : ", {"bold": True}), ("min 40 %, cible 55 % (anti-oscillation)", {})]],
     size=12, color=MUTED)
# 6 blocs
text(s, 7.0, 1.62, 5.7, 0.4, "6 blocs fonctionnels", size=16, bold=True, color=FOREST)
blocks = [("Device", "ESP32 + capteurs"), ("Communication", "MQTT · HTTP"), ("Services", "Hystérésis, commandes"),
          ("Management", "ONLINE / OFFLINE"), ("Security", "Rôles · CSRF"), ("Application", "Django · PWA")]
for i, (head, sub) in enumerate(blocks):
    x, y = 7.0 + (i % 3) * 1.93, 2.15 + (i // 3) * 1.05
    b = card(s, x, y, 1.8, 0.92, WHITE)
    write(b, [[(head, {"bold": True, "color": SAGE, "size": 14})], [(sub, {"size": 11, "color": INK})]],
          anchor=MSO_ANCHOR.MIDDLE, margin=0.14)
sec = card(s, 7.0, 4.45, 5.73, 2.2, FOREST, None, 0.08)
text(s, 7.3, 4.6, 5.2, 0.4, "Sécurité", size=16, bold=True, color=WHITE)
checks = ["Confirmation par cmd_id (10 s)", "Chien de garde OFFLINE (30 s + LWT)",
          "Arrêt à la durée maximale", "Verrou AUTO après alerte"]
for i, c in enumerate(checks):
    x, y = 7.3, 5.08 + i * 0.38
    badge(s, x, y + 0.03, 0.28, "✓", MINT, FOREST, 10)
    text(s, x + 0.42, y, 4.9, 0.34, c, size=14, color=WHITE, anchor=MSO_ANCHOR.MIDDLE)

# =========================================================== 5. Réseau MQTT
s = base(5, "Chapitres 2.6 & 4.1 · Publish / Subscribe", "Architecture réseau et flux MQTT")
nodes = [("ESP32 Wokwi", "MicroPython", FOREST), ("HiveMQ", "préfixe sis-bnm26/", BLUE),
         ("Mosquitto", "pont · 127.0.0.1:1883", SAGE), ("Django run_mqtt", "paho-mqtt", FOREST)]
nw, ngap = 2.45, 0.77
for i, (head, sub, col) in enumerate(nodes):
    x = 0.6 + i * (nw + ngap)
    b = card(s, x, 1.75, nw, 1.15, col, None, 0.14)
    write(b, [[(head, {"bold": True, "size": 17})], [(sub, {"size": 12, "color": MINT_TXT if col != BLUE else WHITE})]],
          color=WHITE, align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE, margin=0.08, space_after=2)
    if i < 3:
        ax = x + nw + 0.1
        arrow(s, MSO_SHAPE.LEFT_RIGHT_ARROW, ax, 2.15, ngap - 0.2, 0.36, MUTED)
links = ["Wi-Fi · TCP 1883", "Bridge MQTT v5", "Localhost"]
for i, l in enumerate(links):
    x = 0.6 + i * (nw + ngap) + nw - 0.35
    text(s, x, 3.0, ngap + 0.7, 0.3, l, size=11, color=MUTED, align=PP_ALIGN.CENTER)
rows = [("Topic", "Sens", "QoS / options", "Rôle"),
        ("farm/telemetry", "ESP32 → Django", "QoS 0", "Mesures toutes les 5 s"),
        ("farm/status", "ESP32 → Django", "QoS 1 · Retained · LWT", "ONLINE / OFFLINE"),
        ("farm/zone/Z0x/command", "Django → ESP32", "QoS 1", "Ordre ON / OFF + cmd_id"),
        ("farm/zone/Z0x/state", "ESP32 → Django", "QoS 1 · Retained", "Confirmation de l'état réel")]
widths = [3.6, 2.35, 2.95, 3.23]
tbl = s.shapes.add_table(len(rows), 4, Inches(0.6), Inches(3.55), Inches(sum(widths)), Inches(0.55 * len(rows))).table
for j, wd in enumerate(widths):
    tbl.columns[j].width = Inches(wd)
for i, row in enumerate(rows):
    tbl.rows[i].height = Inches(0.55)
    for j, val in enumerate(row):
        cell = tbl.cell(i, j)
        cell.fill.solid()
        cell.fill.fore_color.rgb = FOREST if i == 0 else (WHITE if i % 2 else BG)
        cell.vertical_anchor = MSO_ANCHOR.MIDDLE
        cell.margin_left = cell.margin_right = Inches(0.15)
        write(cell, val, size=13 if i else 13, bold=(i == 0 or j == 0),
              color=WHITE if i == 0 else (BLUE if j == 0 else INK), anchor=MSO_ANCHOR.MIDDLE, margin=0.0)
        cell.margin_left = cell.margin_right = Inches(0.15)

# =========================================================== 6. Django MVT
s = base(6, "Chapitre 4.3.4 · Framework Django", "Application Django : architecture MVT et données")
cols = [("T", "Templates", ["4 écrans dynamiques", "AJAX toutes les 3 s", "Chart.js · PWA"], "templates/"),
        ("V", "Views & Services", ["9 endpoints REST / JSON", "Hystérésis (analysis.py)", "Rôles et permissions"],
         "views.py · api_views.py"),
        ("M", "Models", ["Zone · Device · Alert", "SensorReading", "IrrigationEvent", "Contrainte min < cible"],
         "models.py")]
cx0, cw, cgap = 2.4, 2.55, 0.5
for i, (letter, head, items, files) in enumerate(cols):
    x = cx0 + i * (cw + cgap)
    card(s, x, 1.75, cw, 4.2)
    badge(s, x + 0.25, 1.98, 0.7, letter, FOREST if letter != "V" else BLUE, WHITE, 24)
    text(s, x + 1.08, 1.98, cw - 1.2, 0.7, head, size=17, bold=True, color=FOREST, anchor=MSO_ANCHOR.MIDDLE)
    text(s, x + 0.25, 2.95, cw - 0.4, 2.25, [[("•  ", {"color": SAGE, "bold": True}), (it, {})] for it in items],
         size=14, color=INK, space_after=10)
    pill = card(s, x + 0.2, 5.3, cw - 0.4, 0.4, BG, LINE, 0.5)
    write(pill, files, size=11, color=MUTED, align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
    if i < 2:
        arrow(s, MSO_SHAPE.LEFT_RIGHT_ARROW, x + cw + 0.06, 3.7, cgap - 0.12, 0.34)
# navigateur et base
nav = card(s, 0.6, 3.32, 1.3, 1.1, SAGE, None, 0.12)
write(nav, [[("Navigateur", {"bold": True, "size": 13})], [("PC / mobile", {"size": 11})]], color=WHITE,
      align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE, margin=0.04)
arrow(s, MSO_SHAPE.LEFT_RIGHT_ARROW, 1.96, 3.7, 0.38, 0.34)
xe = cx0 + 3 * cw + 2 * cgap
arrow(s, MSO_SHAPE.LEFT_RIGHT_ARROW, xe + 0.06, 3.7, 0.38, 0.34)
db = shape(s, MSO_SHAPE.CAN, xe + 0.5, 3.12, 1.2, 1.5, FOREST)
write(db, [[("SQLite", {"bold": True, "size": 14})], [("5 tables", {"size": 11})]], color=WHITE,
      align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE, margin=0.02)

# =========================================================== 7. Wokwi
s = base(7, "Chapitre 4.2 · Objets IoT en Python", "Simulation matérielle : Wokwi")
# Capture Wokwi (≈ 1,21:1) à gauche sur toute la hauteur, légende du montage à droite
r7 = ratio("similation-wowki.png") or 1.21
img_w = round(4.95 * r7, 2)
capture(s, "similation-wowki.png", 0.6, 1.62, img_w, 4.95,
        "Wokwi : ESP32, 5 potentiomètres (sol), DHT22 et 5 LEDs pompes", "Capture Wokwi")
cx = 0.6 + img_w + 0.35
cw = 12.73 - cx
card(s, cx, 1.62, cw, 4.95)
text(s, cx + 0.35, 1.87, cw - 0.7, 0.4, "Montage simulé", size=18, bold=True, color=FOREST)
wiring = [("ESP32 DevKit V1", "MicroPython · Wi-Fi · client MQTT"),
          ("5 capteurs d'humidité du sol", "Potentiomètres sur l'ADC1 · GPIO 36/39/34/35/32"),
          ("DHT22", "Température et humidité de l'air · GPIO 4"),
          ("5 pompes (LED Z01 à Z05)", "Sorties GPIO 25/26/27/14/13")]
for i, (head, sub) in enumerate(wiring):
    y = 2.5 + i * 1.0
    badge(s, cx + 0.35, y + 0.05, 0.44, str(i + 1), SAGE, WHITE, 13)
    text(s, cx + 0.95, y, cw - 1.25, 0.9, [[(head, {"bold": True, "color": FOREST, "size": 15})], [(sub, {})]],
         size=13, color=INK, space_after=2)

# =========================================================== 8. Interface web
s = base(8, "Chapitres 3.2.10 & 4.3.4 · Application IoT", "Interface web Django")
# Dashboard en grand à gauche ; pilotage des zones et historique empilés à droite.
# Les tailles suivent les proportions réelles des captures (aucune déformation, aucun vide).
TOP, BOTTOM, CAP, GAP_COL, GAP_ROW = 1.5, 6.85, 0.63, 0.45, 0.2   # CAP = légende + espace
r_dash = ratio("dashbord.png") or 1.61
r_zone = ratio("gestion-zones.png") or 2.2
r_hist = ratio("historique.png") or 1.58
H = BOTTOM - TOP
dash_h = H - CAP
dash_w = dash_h * r_dash
right_w = (H - 2 * CAP - GAP_ROW) / (1 / r_zone + 1 / r_hist)
x0 = 0.6 + (12.13 - (dash_w + GAP_COL + right_w)) / 2
xr = x0 + dash_w + GAP_COL
zone_h, hist_h = right_w / r_zone, right_w / r_hist

capture(s, "dashbord.png", x0, TOP, dash_w, dash_h, "Dashboard : KPIs, ESP32 ONLINE, cartes des zones, alertes",
        "Capture 1")
caption(s, x0, TOP + dash_h + 0.1, dash_w, 1, "Dashboard temps réel",
        "KPIs, ESP32 ONLINE, état des 5 zones et dernières alertes")
capture(s, "gestion-zones.png", xr, TOP, right_w, zone_h, "Gestion des zones : AUTO / MANUAL, ON / OFF",
        "Capture 2")
caption(s, xr, TOP + zone_h + 0.08, right_w, 2, "Pilotage des zones", "AUTO / MANUAL · ON / OFF · arrêt d'urgence",
        head_size=14, sub_size=11)
y_hist = TOP + zone_h + CAP + GAP_ROW
capture(s, "historique.png", xr, y_hist, right_w, hist_h, "Historique : filtres, totaux et courbes Chart.js",
        "Capture 3")
caption(s, xr, y_hist + hist_h + 0.08, right_w, 3, "Historique et statistiques", "Courbes Chart.js · V = Q × t",
        head_size=14, sub_size=11)

# =========================================================== 9. Démonstration
s = prs.slides.add_slide(BLANK)
s.background.fill.solid()
s.background.fill.fore_color.rgb = FOREST
pill = card(s, 0.8, 1.35, 2.2, 0.4, SAGE, None, 0.5)
write(pill, "5 minutes", size=13, color=WHITE, bold=True, align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
text(s, 0.8, 1.95, 11.7, 1.0, "Passage à la démonstration en direct", size=40, color=WHITE, bold=True)
text(s, 0.8, 2.95, 11.7, 0.6, "Le système complet, de la simulation ESP32 jusqu'à l'application web",
     size=18, color=MINT_TXT)
steps = [("1", "Wokwi", "ESP32 MicroPython : capteurs, pompes, MQTT"),
         ("2", "Application Django", "Dashboard, pilotage des zones, historique")]
for i, (n, head, sub) in enumerate(steps):
    x = 0.8 + i * 6.05
    card(s, x, 4.15, 5.55, 1.6, SAGE, None, 0.1)
    badge(s, x + 0.3, 4.6, 0.7, n, MINT, FOREST, 20)
    text(s, x + 1.25, 4.4, 4.1, 1.1, [[(head, {"bold": True, "size": 20})], [(sub, {"color": MINT_TXT})]],
         size=14, color=WHITE, anchor=MSO_ANCHOR.MIDDLE, space_after=2)
arrow(s, MSO_SHAPE.RIGHT_ARROW, 6.4, 4.77, 0.42, 0.36, MINT_TXT)
text(s, 0.8, 6.55, 8, 0.4, "Smart Irrigation System · BENMOSTEFA Abdennour", size=12, color=MINT_TXT)
text(s, 11.2, 6.55, 1.53, 0.4, f"9 / {TOTAL}", size=12, color=MINT_TXT, align=PP_ALIGN.RIGHT)
s.notes_slide.notes_text_frame.text = notes_for(9)

prs.core_properties.title = "Smart Irrigation System — Soutenance"
prs.core_properties.author = "BENMOSTEFA Abdennour"
prs.save(OUT)
write_script_md()
print("OK :", OUT)
print("OK :", SCRIPT_MD)
