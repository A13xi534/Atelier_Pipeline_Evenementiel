# Fiche individuelle — @Stormrider78

## Rôle(s)

Plateforme

## Ce que j'ai livré

| PR | Titre | Issue fermée |
|---|---|---|
| #21 | `chore(team): add Stormrider78 as Plateforme` | #1 |
| #23 | `feat(infra): configure Swarm stack with secrets, replicas and rollback` | #8 |
| (PR rendu) | `docs(infra): fill Plateforme section in RENDU.md and individual sheet` | #25 |

## Les reviews que j'ai faites

| PR relue | Ce que j'ai vérifié / proposé |
|---|---|
| #22 | Vérifié le pipeline CI complet (`build`, `scan` Trivy, `e2e`, `push` GHCR) |
| #24 | Validé la mise à jour de `docs/CONTRAT.md` (cases API et Worker cochées) |

## Une difficulté rencontrée et comment je l'ai résolue

En mode Docker Swarm, la directive `tmpfs: [/tmp]` utilisée dans `compose.yml` est ignorée, ce qui bloque Gunicorn avec `read_only: true`, et `restart_policy: on-failure` ne relance pas un conteneur tué car `unhealthy` sorti en code 0. J'ai configuré `volumes: [{type: tmpfs, target: /tmp}]` et `restart_policy: {condition: any}` dans `stack.yml`, ce qui a permis de valider le déploiement `2/2`, le rolling update `1.0.0 → 1.1.0` et le rollback automatique `rollback_completed`.

## Ce que j'ai appris d'un autre rôle

L'intégration du pipeline GitHub Actions (artefacts tarball, scan Trivy SARIF + bloquant `CRITICAL`, job agrégateur `ci-ok`, publication GHCR) côté CI & Ops, et la façon dont l'API et le Worker consomment les Docker secrets avec repli sur variables d'environnement.

## Score `./scripts/check.sh infra` en fin d'atelier

```text
━━ Rôle Plateforme (infra/, compose.yml, stack.yml)
  ✅ Réseaux front et back déclarés
  ✅ api sur front+back, worker sur back seulement, Floci hors de front
  ✅ Named volumes floci-data, prometheus-data, grafana-data
  ✅ api durci (user 10001, cap_drop ALL, read_only, no-new-privileges)
  ✅ worker durci (user 10001, cap_drop ALL, read_only, no-new-privileges)
  ✅ stack.yml valide
  ✅ stack.yml : api et worker consomment les 2 Docker secrets
  ✅ stack.yml : api 2 replicas, update start-first + rollback
  ✅ init-aws.sh est idempotent (2 exécutions sans erreur)
  ✅ Bucket, queue, DLQ (redrive maxReceiveCount=3) et table existent
  ✅ En marche : api attachée à front, worker non

━━ Score
  infra   11 / 11
```
