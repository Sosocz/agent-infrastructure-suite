# Laboratoire du site AIS

Branche `research/laboratoire-site`, dossier `E:/Projects/ais-labo`. Non fusionnée, non publiée. Le portail commercial ne change que d'une entrée de menu.

## Fonctionnement

```
bricks/*/lab.json + studies/*.json + results/*.json → catalogue.py → serve.py (127.0.0.1:8095) → /lab
                                                              └────→ export_lab.py → snapshot.json (si le service est absent)
```

- Le site ne connaît aucun moteur par avance. Questions, chiffres, figures, formulaires et limites viennent du catalogue, relu à chaque requête.
- Service absent : copie figée affichée, état annoncé, calcul désactivé. Jamais de résultat de remplacement.
- Chaque figure porte son origine : données réelles, système réel avec pannes provoquées, modèle exhaustif, simulation. Un calcul lancé par le visiteur est annoncé comme tel.
- Un échec a la même place qu'un succès.

| Page | Contenu |
|---|---|
| `/lab` | Expériences, filtre par origine des données |
| `/lab/<moteur>` | Question, résultat, échec, figures et tableaux, moteur exécutable, équation, limites, travaux antérieurs, empreintes |
| `/lab/failures` | Tous les échecs et critères manqués, tirés des mêmes fichiers que les succès |
| `/lab/open` | Questions ouvertes : énoncé, raison, épreuve prévue, état |
| `/lab/reproduce` | Garantie, contrat, temps, mémoire, scripts et fichiers de résultats de chaque moteur |
| `/lab/compare` | Deux expériences côte à côte |
| `/lab/maths` | Énoncé et garantie de chaque moteur |
| `/lab/library` | Travaux utilisés, contrôles indépendants de Codex 1 |
| `/lab/data/<fichier>` | Fichier mesuré, octet pour octet |

Deux compléments propres à un moteur existent, en option, dans `widgets.tsx` : jouer les pannes d'Effects, voir le hasard d'une sélection.

## Lancer

```powershell
$env:AIS_LAB_REGISTRY = "E:/Projects/ais-rd/research/laboratoire/validation-independante/index.json"; E:/Projects/agent-infrastructure-suite/.venv/Scripts/python.exe E:/Projects/ais-labo/research/next/serve.py
```
```powershell
$env:AIS_LAB_URL = "http://127.0.0.1:8095"; npm --prefix E:/Projects/ais-labo/apps/dashboard run dev -- --port 3100
```

Trois étages distincts, déduits des mesures et non déclarés par les moteurs : **produits** (hors du labo), **prototypes** (mesurés sur données réelles ou non), **questions ouvertes**.

## Contrôler

Construire, lancer le serveur de production, puis :

```powershell
$env:CHROME = "<chrome-headless-shell.exe>"; $env:JOURNEYS = "1"; node E:/Projects/ais-labo/apps/dashboard/e2e/lab.mjs <dossier vide> lab lab/failures lab/open lab/reproduce
```

`e2e/lab.mjs` contrôle quatre largeurs et deux thèmes : débordement, contraste, champs sans nom, erreurs de console et de politique de sécurité. Avec `JOURNEYS`, il se sert du labo : calcul, curseur au clavier, JSON fautif, refus du moteur, comparaison, lien d'évitement, mouvement réduit. Contrôle maison, plus limité qu'axe.

`proxy.ts` pose les en-têtes de sécurité : scripts à jeton unique, pas d'affichage dans un autre site, pas de référent externe. Les attributs `style` restent permis, les graphiques en dépendent.

## Reste

- Le service n'a ni compte ni quota : usage local seulement. Une mise en ligne exige les droits, l'isolation en conteneur et la mesure d'usage d'AIS.
- Formules en MathML pour les sept premiers moteurs, en texte pour les autres.
- Propagation d'une conclusion fausse et chronologie Sync, prévues dans la première étude, non faites.
