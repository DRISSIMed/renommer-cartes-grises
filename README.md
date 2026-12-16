# Renommer les cartes grises

Application Windows (fenêtre simple) qui renomme automatiquement des cartes grises scannées (PDF, PNG, JPG, TIF) avec leur numéro d'immatriculation (ex. `AB-123-CD.pdf`). Fonctionne 100 % hors ligne : PyMuPDF + RapidOCR.

## Télécharger l'exe

- **Actions** : onglet *Actions* → dernier run « Build » réussi → artefact `RenommerCartesGrises` (zip contenant l'exe).
- **Releases** : onglet *Releases* → télécharger `RenommerCartesGrises.exe` de la version voulue.

## Publier une version

```
git tag v1.0.0
git push --tags
```

Le workflow construit l'exe et crée automatiquement la Release.

## Mode d'emploi

1. Double-cliquer sur `RenommerCartesGrises.exe` (le premier lancement peut être lent).
2. Cliquer sur **Parcourir…** et choisir le dossier contenant les scans.
3. Cliquer sur **Lancer**.
4. Les fichiers reconnus sont renommés avec leur immatriculation (suffixe `_2`, `_3`… en cas de doublon).
5. Les fichiers douteux (aucune plaque, plusieurs candidats, lecture impossible) sont déplacés dans le sous-dossier `A_verifier` : à contrôler et renommer à la main.
6. Le tableau affiche une pastille verte pour chaque fichier renommé et rouge pour chaque fichier à vérifier ; la barre de progression disparaît à la fin du traitement.
7. Un journal CSV et un fichier de log sont écrits dans le sous-dossier `logs` du dossier traité.

## Antivirus

L'exe est généré par PyInstaller et n'est pas signé : certains antivirus peuvent le signaler à tort (faux positif). Il est possible d'ajouter une exception ou de le reconstruire soi-même via le workflow.
