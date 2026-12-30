# Sources statistiques officielles

CrimeScope sépare les statistiques officielles des incidents réels sourcés, de
la veille presse non vérifiée et des données fictives. Ce document précise les
séries intégrées, leur date de publication et leurs limites.

## 1. UNODC — Sénégal (2015–2016)

- **Source :** UNODC, enquête sur les tendances de la criminalité (CTS),
  <https://data.unodc.org/datareport/violent-offences>.
- **Fichier local :** `data/unodc_senegal_violent_offences.csv` (8 valeurs,
  années 2015 et 2016).
- **Portée :** statistiques nationales agrégées pour le Sénégal, pas des
  incidents à Dakar.
- **Limite majeure :** certaines catégories se recoupent (`Sexual violence`
  englobe `Rape`, `Sexual assault` et `Other acts of sexual violence`). Elles
  ne doivent jamais être additionnées.
- **Vérification de fraîcheur :** l'API publique UNODC interrogée pour le
  Sénégal ne renvoie pas d'observation CTS postérieure à 2016, même si d'autres
  pays disposent d'années plus récentes. Aucune série nationale récente n'a donc
  pu être ajoutée côté UNODC.

## 2. ANSD — Région de Dakar, interventions des sapeurs-pompiers (2023–2024)

- **Source :** ANSD, *Situation Économique et Sociale de la région de Dakar*,
  édition 2024, publiée en **décembre 2025** (PDF mis en ligne en janvier 2026),
  page 68, tableau IX-1 :
  <https://www.ansd.sn/sites/default/files/2026-01/SES%20DAKAR%202024_VERSION%20FINALE.pdf>.
- **Fichier local :** `data/ansd_dakar_bnsp_2023_2024.csv` (17 catégories ×
  2 années = 34 lignes en format long).
- **Indicateur :** nombre de sorties/interventions de la Brigade nationale des
  sapeurs-pompiers (BNSP) dans la région de Dakar, selon leur nature, en 2023
  et 2024. Le tableau source est intitulé par erreur « en 2022 et en 2023 »
  mais ses colonnes sont bien 2023 et 2024, cohérentes avec le texte et les
  totaux de la page.
- **Portée :** échelle régionale (Dakar), et non communale. Il s'agit
  d'interventions des secours, **pas d'incidents CrimeScope** ni de l'ensemble
  des crimes et délits.
- **Limites de lecture :** les lignes sont organisées par niveaux (0 = total
  officiel, 1 = grand poste, 2 = sous-catégorie d'un grand poste). Les grands
  postes incluent leurs sous-catégories et le total inclut les grands postes :
  **ne pas additionner des lignes de niveaux différents**. Par exemple,
  « Incendies » et « Secours aux victimes » sont deux grands postes distincts,
  mais « Accidents de la circulation » est déjà compté dans « Secours aux
  victimes ». Les catégories « Accident » et « Incendie » de CrimeScope sont
  donc présentées à titre de contexte officiel, sans être confondues avec les
  incidents réels sourcés.

## 3. Séries examinées mais non intégrées

- **ANSD, chapitre Justice du SES Dakar 2024 (décembre 2025), tableau X-5 :**
  répartition des personnes écrouées selon la nature des infractions en 2023 et
  2024. Ces chiffres comptent des personnes écrouées (et non des incidents),
  comportent des colonnes de sous-populations et ne peuvent pas être
  additionnés sans risque d'erreur ; ils ne sont donc pas présentés comme des
  compteurs d'infractions. L'édition 2022–2023 (avril 2025) du même rapport a
  aussi été examinée ; elle est antérieure à l'édition 2024 retenue.
- **Article de presse évoquant 22 422 infractions constatées et 15 189 individus
  déférés :** source secondaire non officielle et non retenue.
- **Autres indicateurs ANSD (population carcérale, taux d'occupation des
  prisons) :** utiles pour le contexte mais étrangers aux catégories d'incidents
  suivies par CrimeScope ; ils ne sont pas mélangés aux statistiques
  d'interventions ni aux incidents réels.

## Règle de publication

Toute statistique officielle ajoutée doit indiquer sa source, sa date de
publication, son territoire, son année et ses limites. Les catégories qui se
recoupent ne sont jamais additionnées entre elles, et aucune statistique
officielle n'est fusionnée avec les incidents réels sourcés ou les données
fictives.
