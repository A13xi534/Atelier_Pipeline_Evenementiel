# 📝 Rendu de l'équipe

> Chaque section est rédigée par le(s) titulaire(s) du rôle, **dans une PR relue par un autre
> membre**. Réponses courtes et précises : 3 à 6 lignes, avec une commande ou un extrait de
> code quand c'est utile. Le post-mortem est rédigé ensemble.

**Équipe** : Equipe ACM · **Dépôt** : https://github.com/A13xi534/Atelier_Pipeline_Evenementiel · **Release** : `v1.0.0`

---

## 1. Rôle API — @yvngxjunior

**Q1.** Pourquoi `POST /upload` renvoie-t-il `202 Accepted` et pas `200 OK` ? Que doit faire le client ensuite ?

> Le traitement du fichier (calcul des lignes, mots, octets et SHA-256) est asynchrone et délégué au worker via SQS : l'API n'a pas encore le résultat au moment où elle répond. `202 Accepted` indique que le dépôt est bien enregistré et pris en charge ; le client récupère le `job_id` retourné et interroge périodiquement `GET /status/<job_id>` jusqu'à obtenir `DONE` ou `FAILED`.

**Q2.** Dans quel ordre l'API écrit-elle dans S3, DynamoDB et SQS ? Que se passerait-il si on envoyait le message SQS **avant** d'écrire `PENDING` ?

> L'ordre est strictement **① S3 (`put_object`) → ② DynamoDB (`put_item` `PENDING`) → ③ SQS (`send_message`)**. Si on envoyait le message SQS avant S3 ou DynamoDB, le worker (très rapide) pourrait consommer le message avant que le fichier existe dans S3 (`NoSuchKey` → `FAILED`), ou voir son état `DONE` écrasé par un `PENDING` écrit trop tard par l'API (condition de course).

**Q3.** Comment l'API obtient-elle ses identifiants AWS en compose, puis en Swarm ? Pourquoi garder un « repli » sur les variables d'environnement ?

> La fonction `read_secret()` lit d'abord le fichier monté par Docker Swarm dans `/run/secrets/aws_access_key_id` et `/run/secrets/aws_secret_access_key`, puis bascule sur `os.environ.get(...)` si le fichier est absent. En `compose` (dev local et tests CI), les Docker secrets n'existent pas : le repli sur les variables d'environnement permet d'utiliser exactement la même image en dev, en tests unitaires (`moto`) et en production Swarm.

**Q4.** Comparez `docker history` de votre image avant / après le multi-stage. Qu'est-ce qui a disparu de l'image finale, et pourquoi la taille ne baisse-t-elle pas autant qu'espéré ?

> Avec le multi-stage (`python:3.12.16-trixie` en `builder` → `python:3.12.16-slim-trixie` en final), tous les outils de compilation (gcc, headers, cache `pip`, `__pycache__`) ont disparu et l'image est tombée à **180 Mo** (< 200 Mo). La réduction reste néanmoins limitée car la base Debian slim + l'interpréteur Python 3.12 + les bibliothèques `boto3`/`botocore` (qui embarquent les définitions JSON des services AWS) représentent déjà l'essentiel du poids.

## 2. Rôle Worker — @kemixx

**Q1.** Que se passe-t-il si le worker plante **entre** `receive_message` et `delete_message` ? Le fichier est-il perdu ? Peut-il être traité deux fois ?

> Le fichier n'est **pas perdu** : il reste dans S3 et le message reste dans SQS. À l'expiration du `VisibilityTimeout`, le message redevient automatiquement visible dans la queue et un autre worker le reprend. Oui, il peut être traité deux fois (garantie *at-least-once* de SQS) : l'écriture `put_item` dans DynamoDB sur la clé `job_id` étant idempotente, le résultat final reste cohérent.

**Q2.** Quelle différence faites-vous entre une erreur « définitive » (→ `FAILED`) et une erreur « passagère » (→ retry puis DLQ) ? Donnez un exemple de chaque.

> Une **erreur définitive** (`PermanentError`) ne pourra jamais réussir même en réessayant : par exemple un fichier S3 inexistant (`NoSuchKey`). Le worker écrit `status=FAILED` avec le motif dans DynamoDB et supprime le message de SQS. Une **erreur passagère ou un message illisible** (ex. JSON malformé ou Floci temporairement injoignable) appelle `change_message_visibility(VisibilityTimeout=0)` pour un nouvel essai ; après `maxReceiveCount=3` échecs, SQS déplace le message en DLQ (`jobs-dlq`) sans jamais bloquer ni faire planter le worker.

**Q3.** Pourquoi un long polling (`WaitTimeSeconds=10`) plutôt qu'une boucle `receive_message` + `sleep(1)` ?

> Le long polling maintient la connexion ouverte jusqu'à 10 s côté SQS et répond immédiatement dès qu'un message arrive : cela réduit fortement le nombre de requêtes vides (moins de CPU, de trafic réseau et de coût sur AWS réel) tout en diminuant la latence moyenne par rapport à un `sleep(1)` fixe.

**Q4.** Avec 2 replicas du worker en Swarm, comment SQS évite-t-il qu'un même message soit traité par les deux en même temps ? Montrez-le avec une requête PromQL.

> Dès qu'un replica appelle `receive_message`, SQS masque temporairement ce message aux autres consommateurs pendant la durée du `VisibilityTimeout`. Pendant `./scripts/load.sh 200 8` en Swarm, la requête PromQL `rate(jobs_processed_total[1m])` (panel par `instance` dans Grafana) affiche deux courbes distinctes correspondant aux 2 replicas découverts via `tasks.worker`, montrant le partage des 200 jobs sans doublon.


## 3. Rôle Plateforme — @Stormrider78

**Q1.** Pourquoi le worker n'est-il **pas** sur le réseau `front` ? Quel risque concret cela évite-t-il ?

> Le worker n'a aucune raison d'être exposé aux utilisateurs : il consomme uniquement SQS, S3 et DynamoDB sur `back` et expose ses métriques en interne à Prometheus (qui est sur `front` et `back`). L'isoler sur `back` applique le principe de moindre privilège et évite qu'un attaquant compromettant un service exposé sur `front` puisse atteindre directement le worker ou Floci.

**Q2.** Named volume ou bind mount : lequel avez-vous utilisé pour quoi, et pourquoi ?

> Les **named volumes** (`floci-data`, `prometheus-data`, `grafana-data`, `portainer-data`) servent aux données persistantes gérées par Docker (survivent à `docker compose down` et évitent les problèmes de droits d'accès). Les **bind mounts en lecture seule (`:ro`)** en `compose` (remplacés par des **`docker configs` immuables** en Swarm) servent aux fichiers de configuration versionnés dans Git (`init-aws.sh`, `prometheus.yml`, provisioning Grafana). Enfin, un **`tmpfs`** sur `/tmp` est utilisé pour le stockage temporaire avec `read_only: true`.

**Q3.** Pourquoi `docker stack deploy` a-t-il besoin d'une registry, alors que `docker compose` non ?

> `docker compose` tourne sur une seule machine locale et peut donc construire les images sur place via la directive `build:`. En mode Swarm, `docker stack deploy` orchestre potentiellement plusieurs nœuds distants qui doivent tous pouvoir tirer la même image immuable par son tag : la directive `build:` est donc ignorée et une registry (ici `localhost:5000` en local ou GHCR) est obligatoire.

**Q4.** Les Docker secrets n'existent qu'en mode Swarm. Où se trouve le secret dans le conteneur, et en quoi est-ce mieux qu'une variable d'environnement ?

> Dans le conteneur Swarm, chaque secret est monté comme un fichier en mémoire (tmpfs) dans `/run/secrets/<nom>` (ici `/run/secrets/aws_access_key_id` et `/run/secrets/aws_secret_access_key`). Contrairement à une variable d'environnement, un secret n'apparaît pas dans `docker inspect`, n'est pas hérité par les processus enfants et risque beaucoup moins de fuiter dans des logs ou des dumps d'erreur.

## 4. Rôle CI & Ops — @A13xi534

**Q1.** Pourquoi scanner l'image **avant** de la pousser sur GHCR, et pas après ?

> Scanner avant le push (`build` → artefact tarball → `scan` Trivy bloquant → `e2e` → `push`) empêche toute image vulnérable (`CRITICAL` corrigée) d'atteindre le registre (principe *shift-left* / *quality gate*). Scanner après exposerait temporairement une image compromise sur GHCR, qui pourrait être tirée par un déploiement avant son retrait.

**Q2.** Pourquoi la protection de `main` exige-t-elle le job `ci-ok` plutôt que directement `e2e` ? (Indice : que vaut un job *sauté* pour GitHub ?)

> Pour la protection de branche GitHub, un job passé à l'état `skipped` (par exemple `e2e` sauté parce que `lint` ou `scan` a échoué) est évalué comme **réussi**. Le job agrégateur `ci-ok` (`if: always()`, `needs: [lint, unit-tests, build, scan, e2e]`) vérifie explicitement que chaque job requis vaut exactement `success`, garantissant un contrôle unique et fiable.

**Q3.** Pourquoi Prometheus utilise-t-il `tasks.api` en Swarm et pas `api` ?

> En Docker Swarm, `api` résout vers une **VIP unique** (load-balancer interne) : Prometheus ne scraperait qu'un seul replica choisi aléatoirement à chaque collecte. Avec `tasks.api` (via `dns_sd_configs`, type `A`), le DNS interne renvoie les **IP individuelles de chaque replica**, ce qui permet de scraper et distinguer chaque conteneur par son label `instance`.

**Q4.** Collez une capture (ou la requête PromQL) du panel Grafana le plus utile pendant `./scripts/load.sh`, et expliquez ce qu'il montre.

> Requête PromQL : `rate(jobs_processed_total[1m])` (panel *« Jobs traités / échoués par instance Worker »* dans `observability/grafana/dashboards/pipeline.json`, couplé à `sum(rate(uploads_total[1m]))` et `histogram_quantile(0.95, sum by (le) (rate(job_processing_seconds_bucket[5m])))`). Pendant `./scripts/load.sh 200 8`, il affiche deux courbes distinctes (une par `instance` découverte via `tasks.worker`), confirmant que les 2 replicas du worker se partagent les 200 jobs SQS en parallèle sans erreur.

## 5. Questions d'équipe

**E1.** Décrivez le rolling update de l'API (version affichée par `/healthz` avant/après) et le rollback sur l'image cassée : commandes, durée, y a-t-il eu une coupure ?

> Stack déployée en `1.0.0` via `./scripts/swarm-up.sh` (`api 2/2`, `worker 2/2`), supervisée en continu par `while true; do curl -s localhost:8000/healthz; echo; sleep 0.5; done`. Le rolling update (`TAG=1.1.0 docker compose build api && TAG=1.1.0 docker compose push api && docker service update --image localhost:5000/pipeline-api:1.1.0 pipeline_api`) a fait coexister `1.0.0` et `1.1.0` (`order: start-first`, `parallelism: 1`) puis basculé sur `{"status":"ok","version":"1.1.0"}` sans aucune coupure. Le déploiement de l'image cassée (`CMD ["false"]`, tag `broken`) a déclenché le rollback automatique (`failure_action: rollback`, `monitor: 30s`) : `docker service inspect pipeline_api --format '{{.UpdateStatus.State}} {{.Spec.TaskTemplate.ContainerSpec.Image}}'` a renvoyé `rollback_completed localhost:5000/pipeline-api:1.1.0`, toujours sans erreur côté client.

**Preuves (sorties réelles, Codespace de @yvngxjunior) :**

*Rolling update `1.0.0` → `1.1.0`* : `curl /healthz` en boucle (toutes les 0,5 s) montre les deux versions qui coexistent pendant la mise à jour (`order: start-first`, 2 replicas), puis la bascule complète sur `1.1.0`. Aucune réponse en erreur ni vide.

```text
{"status":"ok","version":"1.0.0"}
{"status":"ok","version":"1.1.0"}
{"status":"ok","version":"1.0.0"}
{"status":"ok","version":"1.1.0"}
...
{"status":"ok","version":"1.1.0"}
{"status":"ok","version":"1.1.0"}
```

*Rollback sur l'image cassée* (`CMD ["false"]`, tag `broken`) : les tâches `broken` sortent en erreur (`non-zero exit (1)`) et Swarm revient automatiquement à `1.1.0`. La boucle `curl` n'a renvoyé que `{"status":"ok","version":"1.1.0"}`, sans erreur côté client.

```text
$ docker service inspect pipeline_api --format '{{.UpdateStatus.State}} {{.Spec.TaskTemplate.ContainerSpec.Image}}'
rollback_completed localhost:5000/pipeline-api:1.1.0

$ docker service ps pipeline_api
NAME                 IMAGE                                DESIRED STATE   CURRENT STATE                 ERROR
pipeline_api.1       localhost:5000/pipeline-api:1.1.0    Running         Running 3 minutes ago
 \_ pipeline_api.1   localhost:5000/pipeline-api:1.0.0    Shutdown        Shutdown 3 minutes ago
pipeline_api.2       localhost:5000/pipeline-api:broken   Shutdown        Shutdown about a minute ago
 \_ pipeline_api.2   localhost:5000/pipeline-api:broken   Shutdown        Failed about a minute ago     "task: non-zero exit (1)"
 \_ pipeline_api.2   localhost:5000/pipeline-api:1.1.0    Running         Running 3 minutes ago
```

**E2.** Quelle modification du contrat (`docs/CONTRAT.md`) avez-vous dû négocier entre rôles ? Lien vers l'issue ou la PR.

> Issue #3 (*Contrat d'interface v1*), PR #14 (rédaction) et PR #24 (validation finale). Nous avons aligné les variables d'environnement (`BUCKET_NAME`, `QUEUE_NAME`, `TABLE_NAME` au lieu de `S3_BUCKET`/`SQS_QUEUE_URL`/`DYNAMODB_TABLE`), le schéma exact du message SQS (`job_id`, `bucket`, `key`, `submitted_at`), la lecture des Docker secrets (`/run/secrets/`) et le libellé `introuvable` de `PermanentError` entre API, Worker, Plateforme et CI.

**E3.** Quelle review vous a fait trouver un vrai problème ? Lien vers le commentaire.

> Deux reviews décisives : sur la PR #10 (https://github.com/A13xi534/Atelier_Pipeline_Evenementiel/pull/10), détection de placeholders `@SON_LOGIN` non remplacés et de ~260 lignes d'aide `less` dans `EQUIPE.md` ; et sur la PR #17 (https://github.com/A13xi534/Atelier_Pipeline_Evenementiel/pull/17), détection d'un `worker.py` hors contrat (`S3_BUCKET`, `read_secret()` supprimé, signatures incompatibles avec `test_worker.py`) et d'un `Dockerfile` non épinglé avec `curl`, corrigés avant merge (commit `75d9039`).

**E4.** Si vous deviez passer de 1 à 3 nœuds Swarm, que faudrait-il changer (registry, volumes, Floci…) ?

> (1) **Registry** : remplacer `localhost:5000` (locale à un nœud) par une registry partagée accessible depuis tous les nœuds (ex. GHCR ou registry TLS privée). (2) **Volumes & Floci** : les named volumes locaux ne sont pas répliqués entre nœuds ; il faudrait soit contraindre Floci/Prometheus/Grafana sur un nœud dédié (`placement.constraints`), soit utiliser un stockage partagé (NFS / volume distribué) ou les services AWS managés. (3) **Cluster** : ouvrir les ports Swarm inter-nœuds (`2377`, `7946`, `4789`), répartir les replicas `api`/`worker` sur plusieurs nœuds (`spread`) et prévoir 3 managers pour le quorum Raft.

## 6. Post-mortem d'incident (séquence 4)

| | |
|---|---|
| Issue | #… |
| PR de correction | #… |
| Détecté à / résolu à | … / … |

**Résumé** (2 lignes, compréhensible par un non-technicien) :

> …

**Chronologie** :

| Heure | Événement |
|---|---|
| | |

**Cause racine** (les « 5 pourquoi ») :

> …

**Ce qui a bien marché / ce qui a mal marché** :

> …

**Actions pour que ça ne se reproduise pas** (avec un responsable chacune) :

- [ ] …
