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


def traiter_dossier(dossier: Path, log, progression):
    fichiers = sorted(p for p in dossier.iterdir() if p.is_file() and p.suffix.lower() in EXTENSIONS)
    if not fichiers:
        log("Aucun fichier à traiter.")
        return
    doute = dossier / DOSSIER_DOUTE
    journal = dossier / f"journal_{datetime.now():%Y%m%d_%H%M%S}.csv"
    ok = ko = 0
    with open(journal, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["ancien_nom", "nouveau_nom", "statut", "detail"])
        for i, p in enumerate(fichiers, 1):
            immat, raison = lire_immatriculation(p)
            if immat:
                cible = nom_libre(dossier, immat, p.suffix.lower())
                p.rename(cible)
                ok += 1
                log(f"✔ {p.name} → {cible.name}")
                w.writerow([p.name, cible.name, "OK", ""])
            else:
                doute.mkdir(exist_ok=True)
                cible = nom_libre(doute, p.stem, p.suffix.lower())
                p.rename(cible)
                ko += 1
                log(f"⚠ {p.name} → {DOSSIER_DOUTE}/ ({raison})")
                w.writerow([p.name, cible.name, "A_VERIFIER", raison])
            progression(i, len(fichiers))
    log(f"\nTerminé : {ok} renommés, {ko} à vérifier. Journal : {journal.name}")


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Renommage cartes grises")
        self.geometry("720x480")
        self.dossier = tk.StringVar()

        top = ttk.Frame(self, padding=10)
        top.pack(fill="x")
        ttk.Entry(top, textvariable=self.dossier).pack(side="left", fill="x", expand=True)
        ttk.Button(top, text="Parcourir…", command=self.choisir).pack(side="left", padx=5)
        self.btn = ttk.Button(top, text="Lancer", command=self.lancer)
        self.btn.pack(side="left")

        self.barre = ttk.Progressbar(self, maximum=100)
        self.barre.pack(fill="x", padx=10)
        self.zone = scrolledtext.ScrolledText(self, state="disabled", font=("Consolas", 10))
        self.zone.pack(fill="both", expand=True, padx=10, pady=10)

    def choisir(self):
        d = filedialog.askdirectory()
        if d:
            self.dossier.set(d)

    def log(self, msg):
        def _w():
            self.zone.configure(state="normal")
            self.zone.insert("end", msg + "\n")
            self.zone.see("end")
            self.zone.configure(state="disabled")
        self.after(0, _w)

    def progression(self, i, n):
        self.after(0, lambda: self.barre.configure(value=100 * i / n))

    def lancer(self):
        d = Path(self.dossier.get())
        if not d.is_dir():
            messagebox.showwarning("Dossier", "Choisissez un dossier valide.")
            return
        self.btn.configure(state="disabled")
        self.log("Chargement du moteur OCR…")

        def tache():
            try:
                traiter_dossier(d, self.log, self.progression)
            except Exception as e:
                self.log(f"Erreur : {e}")
            finally:
                self.after(0, lambda: self.btn.configure(state="normal"))

        threading.Thread(target=tache, daemon=True).start()


if __name__ == "__main__":
    App().mainloop()
