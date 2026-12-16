"""
Renommage automatique de cartes grises scannées (PDF / images).
100 % hors ligne : PyMuPDF (lecture PDF) + RapidOCR (OCR) + regex.
"""
import csv
import re
import threading
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, scrolledtext, ttk

import fitz  # PyMuPDF
import numpy as np
from rapidocr_onnxruntime import RapidOCR

EXTENSIONS = {".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff"}
DOSSIER_DOUTE = "A_verifier"
DOSSIER_LOGS = "logs"

# SIV : AB-123-CD (les lettres I, O, U ne sont jamais utilisées)
RE_SIV = re.compile(r"(?<![A-Z0-9])([A-HJ-NP-TV-Z]{2})[\s\-.]?(\d{3})[\s\-.]?([A-HJ-NP-TV-Z]{2})(?![A-Z0-9])")
# FNI (ancien) : 1234 AB 56 / 123 ABC 75
RE_FNI = re.compile(r"(?<![A-Z0-9])(\d{1,4})[\s\-.]?([A-Z]{1,3})[\s\-.]?(\d{2}|2A|2B)(?![A-Z0-9])")

_ocr = None


def get_ocr():
    global _ocr
    if _ocr is None:
        _ocr = RapidOCR()
    return _ocr


def pages_en_images(chemin: Path, max_pages=2):
    """Retourne une liste d'images numpy RGB (200 dpi) pour les premières pages."""
    doc = fitz.open(chemin)
    images = []
    for i, page in enumerate(doc):
        if i >= max_pages:
            break
        pix = page.get_pixmap(dpi=200, colorspace=fitz.csRGB, alpha=False)
        img = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, 3)
        images.append(img)
    doc.close()
    return images


def extraire_plaques(texte: str):
    texte = texte.upper()
    trouves = set()
    for m in RE_SIV.finditer(texte):
        trouves.add(f"{m.group(1)}-{m.group(2)}-{m.group(3)}")
    # FNI seulement si aucun SIV (évite les faux positifs)
    if not trouves:
        for m in RE_FNI.finditer(texte):
            trouves.add(f"{m.group(1)}{m.group(2)}{m.group(3)}")
    return trouves


def lire_immatriculation(chemin: Path):
    """Retourne (immat | None, raison)."""
    ocr = get_ocr()
    try:
        if chemin.suffix.lower() == ".pdf":
            images = pages_en_images(chemin)
        else:
            pix = fitz.Pixmap(str(chemin))
            if pix.n != 3 or pix.alpha:
                pix = fitz.Pixmap(fitz.csRGB, pix)
            images = [np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, 3)]
    except Exception as e:
        return None, f"lecture impossible ({e})"

    for img in images:
        # on essaie 0°, 180°, 90°, 270° si le scan est mal orienté
        for rot in (0, 2, 1, 3):
            im = np.ascontiguousarray(np.rot90(img, rot))
            resultat, _ = ocr(im)
            if not resultat:
                continue
            texte = "\n".join(r[1] for r in resultat)
            plaques = extraire_plaques(texte)
            if len(plaques) == 1:
                return plaques.pop(), "ok"
            if len(plaques) > 1:
                return None, f"plusieurs candidats : {', '.join(sorted(plaques))}"
    return None, "aucune immatriculation trouvée"


def nom_libre(dossier: Path, base: str, ext: str) -> Path:
    cible = dossier / f"{base}{ext}"
    n = 2
    while cible.exists():
        cible = dossier / f"{base}_{n}{ext}"
        n += 1
    return cible


def traiter_dossier(dossier: Path, log, progression, resultat=None):
    """Traite le dossier. `resultat(ok, nom_source, nom_final, detail)` est appelé par fichier."""
    fichiers = sorted(p for p in dossier.iterdir() if p.is_file() and p.suffix.lower() in EXTENSIONS)
    if not fichiers:
        log("Aucun fichier à traiter.")
        return 0, 0
    doute = dossier / DOSSIER_DOUTE
    logs = dossier / DOSSIER_LOGS
    logs.mkdir(exist_ok=True)
    horodatage = f"{datetime.now():%Y%m%d_%H%M%S}"
    journal = logs / f"journal_{horodatage}.csv"
    fichier_log = logs / f"traitement_{horodatage}.log"
    ok = ko = 0

    def ecrire_log(msg):
        log(msg)
        with open(fichier_log, "a", encoding="utf-8") as fl:
            fl.write(f"{datetime.now():%H:%M:%S} {msg}\n")

    with open(journal, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["ancien_nom", "nouveau_nom", "statut", "detail"])
        for i, p in enumerate(fichiers, 1):
            immat, raison = lire_immatriculation(p)
            if immat:
                cible = nom_libre(dossier, immat, p.suffix.lower())
                p.rename(cible)
                ok += 1
                ecrire_log(f"OK  {p.name} -> {cible.name}")
                w.writerow([p.name, cible.name, "OK", ""])
                if resultat:
                    resultat(True, p.name, cible.name, "")
            else:
                doute.mkdir(exist_ok=True)
                cible = nom_libre(doute, p.stem, p.suffix.lower())
                p.rename(cible)
                ko += 1
                ecrire_log(f"KO  {p.name} -> {DOSSIER_DOUTE}/ ({raison})")
                w.writerow([p.name, cible.name, "A_VERIFIER", raison])
                if resultat:
                    resultat(False, p.name, f"{DOSSIER_DOUTE}/{cible.name}", raison)
            progression(i, len(fichiers))
    ecrire_log(f"Terminé : {ok} renommés, {ko} à vérifier. Journal : {DOSSIER_LOGS}/{journal.name}")
    return ok, ko


# Palette
BLEU = "#1F3A5F"
BLEU_CLAIR = "#2F6DB5"
FOND = "#F4F6F9"
VERT = "#1E9E57"
ROUGE = "#D64545"


def icone_ronde(master, couleur, taille=16):
    img = tk.PhotoImage(master=master, width=taille, height=taille)
    r = taille / 2 - 1
    c = taille / 2
    for x in range(taille):
        for y in range(taille):
            if (x - c + 0.5) ** 2 + (y - c + 0.5) ** 2 <= r * r:
                img.put(couleur, (x, y))
    return img


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Renommage cartes grises")
        self.geometry("860x560")
        self.minsize(720, 440)
        self.configure(bg=FOND)
        self.dossier = tk.StringVar()

        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure("TFrame", background=FOND)
        style.configure("TLabel", background=FOND, font=("Segoe UI", 10))
        style.configure("Accent.TButton", font=("Segoe UI", 10, "bold"), foreground="white",
                        background=BLEU_CLAIR, padding=(16, 6), borderwidth=0)
        style.map("Accent.TButton", background=[("active", BLEU), ("disabled", "#9AA7B8")])
        style.configure("TButton", font=("Segoe UI", 10), padding=(12, 6))
        style.configure("TEntry", padding=6)
        style.configure("Treeview", font=("Segoe UI", 10), rowheight=28, background="white",
                        fieldbackground="white", borderwidth=0)
        style.configure("Treeview.Heading", font=("Segoe UI", 10, "bold"), background="#E3E8EF",
                        foreground=BLEU, relief="flat")
        style.configure("Modern.Horizontal.TProgressbar", troughcolor="#E3E8EF",
                        background=BLEU_CLAIR, thickness=8, borderwidth=0)

        entete = tk.Frame(self, bg=BLEU, height=64)
        entete.pack(fill="x")
        entete.pack_propagate(False)
        tk.Label(entete, text="Renommage des cartes grises", bg=BLEU, fg="white",
                 font=("Segoe UI", 16, "bold")).pack(side="left", padx=20)
        tk.Label(entete, text="OCR hors ligne", bg=BLEU, fg="#B8C7DB",
                 font=("Segoe UI", 10)).pack(side="right", padx=20)

        top = ttk.Frame(self, padding=(20, 16, 20, 8))
        top.pack(fill="x")
        ttk.Entry(top, textvariable=self.dossier).pack(side="left", fill="x", expand=True, ipady=2)
        ttk.Button(top, text="Parcourir…", command=self.choisir).pack(side="left", padx=8)
        self.btn = ttk.Button(top, text="Lancer", style="Accent.TButton", command=self.lancer)
        self.btn.pack(side="left")

        self.barre = ttk.Progressbar(self, maximum=100, style="Modern.Horizontal.TProgressbar")
        self.cadre_barre = ttk.Frame(self, padding=(20, 0, 20, 8))
        self.barre.pack(in_=self.cadre_barre, fill="x")

        self.compteurs = tk.Frame(self, bg=FOND)
        self.compteurs.pack(fill="x", padx=20, pady=(0, 8))
        self.icone_ok = icone_ronde(self, VERT)
        self.icone_ko = icone_ronde(self, ROUGE)
        self.lbl_total = self.carte("Fichiers à traiter", BLEU_CLAIR, "#E6EEF8")
        self.lbl_ok = self.carte("Renommés (OK)", VERT, "#E3F5EB")
        self.lbl_ko = self.carte("À vérifier (KO)", ROUGE, "#FBE8E8")
        self.lbl_etat = ttk.Label(self, text="", foreground="#5B6B80")
        self.lbl_etat.pack(fill="x", padx=22)

        corps = ttk.Frame(self, padding=(20, 4, 20, 20))
        corps.pack(fill="both", expand=True)
        self.tableau = ttk.Treeview(corps, columns=("fichier", "resultat", "detail"), selectmode="browse")
        self.tableau.heading("#0", text="")
        self.tableau.column("#0", width=40, stretch=False, anchor="center")
        self.tableau.heading("fichier", text="Fichier d'origine")
        self.tableau.heading("resultat", text="Nouveau nom")
        self.tableau.heading("detail", text="Détail")
        self.tableau.column("fichier", width=220)
        self.tableau.column("resultat", width=220)
        self.tableau.column("detail", width=300)
        defil = ttk.Scrollbar(corps, orient="vertical", command=self.tableau.yview)
        self.tableau.configure(yscrollcommand=defil.set)
        self.tableau.pack(side="left", fill="both", expand=True)
        defil.pack(side="right", fill="y")
        self.tableau.tag_configure("ok", foreground="#14683A")
        self.tableau.tag_configure("ko", foreground="#A32D2D")
        self.nb_ok = self.nb_ko = 0

    def carte(self, titre, couleur, fond):
        cadre = tk.Frame(self.compteurs, bg=fond)
        cadre.pack(side="left", fill="x", expand=True, padx=4)
        tk.Frame(cadre, bg=couleur, width=6).pack(side="left", fill="y")
        interieur = tk.Frame(cadre, bg=fond)
        interieur.pack(side="left", padx=14, pady=8)
        valeur = tk.Label(interieur, text="0", bg=fond, fg=couleur, font=("Segoe UI", 22, "bold"))
        valeur.pack(anchor="w")
        tk.Label(interieur, text=titre, bg=fond, fg="#4A5A70", font=("Segoe UI", 9)).pack(anchor="w")
        return valeur

    def choisir(self):
        d = filedialog.askdirectory()
        if d:
            self.dossier.set(d)

    def log(self, msg):
        self.after(0, lambda: self.lbl_etat.configure(text=msg[:110]))

    def ajouter_resultat(self, ok, source, final, detail):
        def _w():
            if ok:
                self.nb_ok += 1
                self.lbl_ok.configure(text=str(self.nb_ok))
            else:
                self.nb_ko += 1
                self.lbl_ko.configure(text=str(self.nb_ko))
            self.tableau.insert("", "end", image=self.icone_ok if ok else self.icone_ko,
                                values=(source, final, detail), tags=("ok" if ok else "ko",))
            self.tableau.yview_moveto(1)
        self.after(0, _w)

    def progression(self, i, n):
        self.after(0, lambda: self.barre.configure(value=100 * i / n))

    def lancer(self):
        d = Path(self.dossier.get())
        if not d.is_dir():
            messagebox.showwarning("Dossier", "Choisissez un dossier valide.")
            return
        self.btn.configure(state="disabled")
        self.tableau.delete(*self.tableau.get_children())
        self.nb_ok = self.nb_ko = 0
        total = sum(1 for p in d.iterdir() if p.is_file() and p.suffix.lower() in EXTENSIONS)
        self.lbl_total.configure(text=str(total))
        self.lbl_ok.configure(text="0")
        self.lbl_ko.configure(text="0")
        self.barre.configure(value=0)
        self.cadre_barre.pack(fill="x", before=self.compteurs)
        self.log("Chargement du moteur OCR…")

        def fin():
            self.cadre_barre.pack_forget()
            self.btn.configure(state="normal")

        def tache():
            try:
                traiter_dossier(d, self.log, self.progression, self.ajouter_resultat)
            except Exception as e:
                self.log(f"Erreur : {e}")
            finally:
                self.after(0, fin)

        threading.Thread(target=tache, daemon=True).start()


if __name__ == "__main__":
    App().mainloop()
