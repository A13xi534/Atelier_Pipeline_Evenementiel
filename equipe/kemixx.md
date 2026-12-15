# Fiche individuelle — @kemixx

## Rôle(s)

Worker

## Ce que j'ai livré

| PR | Titre | Issue fermée |
|---|---|---|
| #11 | `chore(team): add kemixx as Worker` | #1 |
| #17 | `feat(worker): implement worker processing, metrics, dockerfile, and tests` | #20 |
| #30 | `docs(worker): fill Worker section in RENDU.md and individual sheet` | #25 |

## Les reviews que j'ai faites

| PR relue | Ce que j'ai vérifié / proposé |
|---|---|
| #26 | Relu et approuvé la section CI & Ops de `RENDU.md` et la fiche `equipe/A13xi534.md` |

## Une difficulté rencontrée et comment je l'ai résolue

Ma première implémentation de `worker.py` ne suivait pas exactement les noms de variables du contrat (`BUCKET_NAME`/`QUEUE_NAME`/`TABLE_NAME`) ni la signature attendue par `worker/tests/test_worker.py`, et le Dockerfile installait `curl` (rejeté par `hadolint`). Suite à la review sur la PR #17, j'ai réaligné `worker.py` (en conservant `read_secret()` et `PermanentError`) et remplacé le `HEALTHCHECK` par Python `urllib.request`, faisant passer `pytest`, `hadolint` et `check.sh worker` à 10/10.

## Ce que j'ai appris d'un autre rôle

L'utilisation des Docker secrets en Swarm et la gestion du `RedrivePolicy` SQS/DLQ côté Plateforme, ainsi que l'intégration des linters (`ruff`, `hadolint`) et tests `e2e` dans GitHub Actions côté CI & Ops.

## Score `./scripts/check.sh worker` en fin d'atelier

```text
━━ Rôle Worker (worker/)
  ✅ Image localhost:5000/pipeline-worker:1.0.0 construite
  ✅ L'image tourne avec un utilisateur non-root (USER 10001)
  ✅ Dockerfile multi-stage (≥ 2 FROM)
  ✅ Image < 200 Mo (actuellement 186 Mo)
  ✅ HEALTHCHECK présent dans l'image
  ✅ Un message valide produit un item DONE avec les bonnes valeurs
  ✅ Un message invalide finit en FAILED ou en DLQ (sans planter le worker)
  ✅ Le worker est toujours en vie après le message invalide
  ✅ :9100/metrics expose jobs_processed_total
  ✅ Tests unitaires worker/ (pytest)

━━ Score
  worker  10 / 10
```
