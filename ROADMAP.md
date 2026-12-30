# Feuille de route CrimeScope

Cette feuille de route reprend les limites documentées dans le README et
l'état réel du dépôt. Elle est volontairement courte et mise à jour à chaque
étape terminée.

## Principes

- Séparer strictement les incidents réels sourcés, les données fictives de
  démonstration, la veille presse non vérifiée et les statistiques officielles.
- Ne publier que des métadonnées publiques : aucun nom de personne, aucun texte
  d'article, aucune donnée interne de police.
- N'accepter un incident réel que depuis une source publique vérifiable et un
  lien HTTPS.
- Garder des tests automatiques et la CI verte pour chaque évolution.

## État actuel

- Tableau de bord Streamlit en mode réel par défaut, mode fictif séparé,
  filtres, carte, graphiques et rapport PDF.
- Incidents réels sourcés validés par schéma strict, avec 27 lignes issues
  de sources publiques (APS, Gendarmerie nationale, médias sénégalais)
  couvrant les sept catégories et 18 communes.
- Veille presse quotidienne (flux RSS sénégalais, SQLite local, instantané JSON
  versionné, workflow GitHub Actions).
- Statistiques officielles : UNODC pour le Sénégal (2015–2016) et ANSD pour
  les interventions des secours dans la région de Dakar (2023–2024), avec
  sources, dates de publication et limites documentées
  ([docs/sources_officielles.md](docs/sources_officielles.md)).
- Snapshot OpenStreetMap : 5 départements, 53 communes, 132 quartiers nommés
  et points d'intérêt.
- ScopIA avec données internationales (UCDP, GDELT, presse internationale).
- Logo CrimeScope et icône ScopIA intégrés ; 245 tests automatisés.

## Priorités

### P1 — Fiabiliser et enrichir les incidents réels

- [x] Définir le schéma strict et la validation des lignes.
- [x] Ajouter de premiers incidents réels complémentaires : agression,
      incendie, trafic et accident.
- [x] Poursuivre la collecte à partir d'APS et d'autres sources publiques
      vérifiables, sans jamais recopier de texte d'article.
- [x] Augmenter le nombre de communes couvertes (18 sur 53 actuellement).
- [x] Réduire ou documenter les lignes sans commune renseignée (5
      actuellement) : aucune attribution incertaine n'a été forcée et chaque
      cas est justifié dans
      [docs/incidents_sans_commune.md](docs/incidents_sans_commune.md).
- [x] Afficher un indicateur simple de couverture pour montrer les communes
      sans incident documenté.

### P2 — Relier la veille presse à l'application déployée

- [x] Choisir un stockage partagé lisible par l'application Streamlit
      (`data/veille_presse.json` versionné, métadonnées seules).
- [x] Relier la collecte quotidienne du workflow GitHub Actions à ce stockage
      et lire l'instantané en secours dans l'application.
- [x] Conserver la séparation entre titres non vérifiés et incidents réels.

### P3 — Mettre à jour les statistiques officielles

- [x] Chercher des séries officielles plus récentes (ANSD, UNODC) et les
      intégrer avec leur date de publication et leurs limites. L'API UNODC ne
      fournit rien après 2016 pour le Sénégal ; le SES Dakar 2024 de l'ANSD
      ajoute les interventions des sapeurs-pompiers 2023–2024.
- [x] Ne pas additionner les catégories qui se recoupent : les niveaux ANSD
      total, grands postes et sous-catégories sont affichés avec une limite
      explicite ; les catégories UNODC qui se chevauchent sont signalées.

### P4 — Compléter la couverture OpenStreetMap

- [x] Documenter les 28 communes sans quartier nommé dans le snapshot
      ([docs/couverture_osm.md](docs/couverture_osm.md)).
- [x] Prévoir une procédure de rafraîchissement contrôlée des points d'intérêt
      ([docs/couverture_osm.md](docs/couverture_osm.md)).

### Maintenance

- [x] Retirer le dossier imbriqué obsolète `crimescope/` et l'image de logo
      orpheline `assets/crimescope-logo.png`.
- [x] Statuer sur `data/osm_poi.csv`, dont seuls les horodatages de collecte
      ont été modifiés localement (modification locale annulée pour conserver
      l'état suivi par Git).
