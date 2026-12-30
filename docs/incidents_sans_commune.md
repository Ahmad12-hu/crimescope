# Incidents réels sans commune renseignée

Le fichier `data/incidents_reels.csv` contient **27 incidents réels sourcés**,
dont **5 lignes dont la commune reste `Non renseigné`**. La règle est stricte :
une commune n'est renseignée que lorsqu'elle peut être rattachée sans ambiguïté
à l'une des 53 communes du snapshot OpenStreetMap. Un titre de presse, un lieu-dit
ou une enseigne ne suffisent pas lorsqu'ils couvrent plusieurs communes ou ne
désignent pas une commune précise.

Ces cinq lignes ont été vérifiées dans le corps des articles sources. Aucune ne
permet un rattachement fiable à une seule commune ; elles restent donc
`Non renseigné` plutôt que d'inventer une localisation.

| Date de l'événement | Type | Source et lien | Ce que dit la source | Pourquoi la commune reste `Non renseigné` |
| --- | --- | --- | --- | --- |
| 2026-10-26 | accident | APS — [article](https://aps.sn/cinq-personnes-perissent-dans-un-accident-sur-le-site-de-mbeubeuss-medias/) | Accident sur le site du dépotoir d'ordures de Mbeubeuss, sans commune citée. | Le polygone OSM de la décharge de Mbeubeuss chevauche deux communes : environ 60 % dans la Commune de Keur Massar Nord et 40 % dans la Commune de Malika. Le lieu ne permet pas de choisir une seule commune. |
| 2026-07-25 | trafic | APS — [article](https://aps.sn/trafic-de-drogue-un-reseau-international-demantele-six-arrestations-a-dakar-police/) | Réseau actif à Ouakam, Ngor, les Almadies et Point E, avec une perquisition à Grand Dakar. | L'opération et le réseau concernent plusieurs quartiers rattachés à plusieurs communes distinctes. Aucune commune unique ne représente l'ensemble du fait. |
| 2026-03-31 | vandalisme | APS — [article](https://aps.sn/vandalisme-contre-des-bus-aftu-letat-ouvre-une-enquete-et-promet-des-sanctions/) | 50 bus AFTU saccagés « dans des terminus », sans commune précisée. | Le nombre de terminus et leur localisation ne sont pas détaillés dans l'article. Aucune commune ne peut être isolée. |
| 2026-01-02 | cambriolage | APS — [article](https://aps.sn/cambriolage-a-auchan-thiaroye-un-suspect-interpelle-par-la-gendarmerie/) | Cambriolage à la « boutique Auchan de Thiaroye » ; les brigades de Keur Massar et de Thiaroye interviennent. | L'article ne cite aucune commune. Le nom « Thiaroye » correspond à plusieurs communes du snapshot (Thiaroye-Gare, Thiaroye-sur-Mer, Djidah Thiaroye Kaw). Les points d'intérêt trouvés sur des sources cartographiques secondaires ne permettent pas d'identifier avec certitude la commune de la boutique visée. |
| 2025-04-21 | accident | APS — [article](https://aps.sn/lun-des-protagonistes-de-la-course-poursuite-automobile-sur-lautoroute-a-peage-a-ete-arrete/) | Course-poursuite et renversement d'un camion sur l'autoroute de l'Avenir, « entre Pikine et Thiaroye ». | Le fait est explicitement situé entre deux zones et sur un axe intercommunal. Aucune commune unique ne peut être retenue. |

## Pourquoi ne pas compléter ces lignes avec des sources secondaires ?

- **Pas de commune inventée :** l'indicateur de couverture ne doit pas gagner
  de communes au prix d'une attribution incertaine.
- **Pas de géocodage d'un lieu-dit :** un même nom peut exister dans plusieurs
  communes, et un site connu peut chevaucher plusieurs limites administratives.
- **Séparation des niveaux :** ces lignes restent des incidents réels sourcés
  tant que leur source est valide ; seule la commune manque. Elles ne sont ni
  supprimées ni remplacées par des données fictives.

L'indicateur de couverture affiché dans l'application compte ces 5 lignes dans
le total des incidents validés, mais pas dans les communes couvertes. Toute
amélioration future devra s'appuyer sur une source publique explicite ou sur un
document officiel permettant d'identifier la commune sans ambiguïté.
