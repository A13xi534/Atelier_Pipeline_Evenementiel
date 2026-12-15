# Fiche individuelle — @yvngxjunior

## Rôle(s)

API

## Ce que j'ai livré

| PR | Titre | Issue fermée |
|---|---|---|
| #9 | `chore(team): add yvngxjunior as API` | #1 |
| #19 | `feat(api): implement API routes, metrics and multi-stage Dockerfile` | #13 |
| #24 | `docs(docs): check API and Worker validation in CONTRAT.md` | #3 |
| (PR rendu) | `docs(api): fill API section in RENDU.md and individual sheet` | #25 |

## Les reviews que j'ai faites

| PR relue | Ce que j'ai vérifié / proposé |
|---|---|
| #2 | Vérifié `EQUIPE.md`, `CODEOWNERS`, fiche individuelle et badge CI du README |
| #14 | Relu le contrat d'interface `docs/CONTRAT.md` pour la partie routes HTTP et message SQS |
| #15 | Vérifié le script idempotent `infra/init/init-aws.sh` |
| #16 | Vérifié la configuration Prometheus (`api:8000/metrics`) et le dashboard Grafana |
| #18 | Vérifié `compose.yml` (réseaux `front`/`back`, durcissement `x-hardening`) |
| #22 | Vérifié le pipeline CI complet (`build`, `scan` Trivy, `e2e`, `push` GHCR) |

## Une difficulté rencontrée et comment je l'ai résolue

L'image `python:3.12.16-slim-trixie` ne contient pas `curl`, ce qui rendait le `HEALTHCHECK` `unhealthy` ; j'ai remplacé le check par une commande Python (`urllib.request.urlopen`) et respecté la contrainte `read_only` + `USER 10001`. J'ai aussi corrigé le lien `Closes #N` dans mes descriptions de PR pour passer `pr-hygiene`.

## Ce que j'ai appris d'un autre rôle

Le fonctionnement des Docker secrets et du rolling update `start-first` / rollback automatique dans Docker Swarm (rôle Plateforme), ainsi que la sécurisation du pipeline CI avec Trivy bloquant avant publication sur GHCR (rôle CI & Ops).

## Score `./scripts/check.sh api` en fin d'atelier

```text
━━ Rôle API (api/)
  ✅ Image localhost:5000/pipeline-api:1.0.0 construite
  ✅ L'image tourne avec un utilisateur non-root (USER 10001)
  ✅ Dockerfile multi-stage (≥ 2 FROM)
  ✅ Image < 200 Mo (actuellement 180 Mo)
  ✅ HEALTHCHECK présent dans l'image
  ✅ GET /healthz → 200 {"status": "ok"}
  ✅ POST /upload → 202 + job_id
  ✅ GET /status/<id> → 200 (et 404 si inconnu)
  ✅ GET /metrics expose uploads_total, http_requests_total, upload_bytes
  ✅ Tests unitaires api/ (pytest)

━━ Score
  api     10 / 10
```
