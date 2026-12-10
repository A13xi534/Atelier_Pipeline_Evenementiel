# 📜 Contrat d'interface — v1

> Source de vérité partagée par l'API, le worker, la plateforme et la CI.
> À remplir **ensemble** en séquence 0, puis à valider dans l'issue « Contrat d'interface v1 »
> (template `📜 Contrat d'interface`). Toute modification ultérieure passe par une PR relue
> par les rôles concernés.
>
> Validé par : API ☐ · Worker ☐ · Plateforme ☑ · CI & Ops ☑

## Ressources AWS (Floci)

| Élément | Valeur |
|---|---|
| Endpoint (dans le réseau Docker) | `http://floci:4566` |
| Région | `us-east-1` |
| Bucket S3 | `uploads` |
| Queue SQS | `jobs` |
| Dead-letter queue | `jobs-dlq`, `maxReceiveCount=3` |
| Table DynamoDB | `results`, clé de partition `job_id` (type `S`, `PAY_PER_REQUEST`) |
| Clé S3 d'un fichier | `<job_id>/<filename>` (`filename` nettoyé par `secure_filename`, défaut `fichier`) |

## Message SQS (JSON, publié par l'API)

```json
{
  "job_id": "550e8400-e29b-41d4-a716-446655440000",
  "bucket": "uploads",
  "key": "550e8400-e29b-41d4-a716-446655440000/rapport.txt",
  "submitted_at": "2026-01-01T12:00:00+00:00"
}
```

## Item DynamoDB (`results`)

| Attribut | Type | Écrit par | Remarque |
|---|---|---|---|
| `job_id` | S | API / Worker | clé de partition (UUID v4) |
| `status` | S | API / Worker | valeurs possibles : `PENDING`, `DONE`, `FAILED` |
| `filename` | S | API / Worker | nom de fichier sécurisé |
| `submitted_at` | S | API | date ISO-8601 UTC |
| `processed_at` | S | Worker | date ISO-8601 UTC |
| `lines` | N | Worker | nombre de lignes (`DONE`) |
| `words` | N | Worker | nombre de mots (`DONE`) |
| `bytes` | N | Worker | taille en octets (`DONE`) |
| `sha256` | S | Worker | empreinte SHA-256 hexadécimale (`DONE`) |
| `error` | S | Worker | message d'erreur (`FAILED`, ex. fichier introuvable) |

## API HTTP (port 8000)

| Route | Requête | Réponses |
|---|---|---|
| `POST /upload` | `multipart/form-data`, champ `file` (≤ 10 Mo) | `202 {"job_id": "<uuid>"}` · `400` si manquant · `413` si > 10 Mo |
| `GET /status/<job_id>` | `job_id` | `200` item DynamoDB JSON · `404` si inconnu |
| `GET /healthz` | — | `200 {"status": "ok", "version": "<APP_VERSION>"}` · `503` si Floci KO |
| `GET /metrics` | — | `200` format texte Prometheus |

## Gestion des erreurs du worker

| Cas | Décision |
|---|---|
| Succès | Écrit `status=DONE` (+ stats, `filename`, `processed_at`) dans DynamoDB, `delete_message`, `jobs_processed_total` |
| Fichier S3 absent | `PermanentError` → écrit `status=FAILED` (+ `error` mentionnant « introuvable »), `delete_message`, `jobs_failed_total` |
| Message illisible | `change_message_visibility(VisibilityTimeout=0)` pour retry immédiat (→ `jobs-dlq` après `maxReceiveCount=3`), `jobs_failed_total` ; ne plante jamais |

## Métriques Prometheus

| Service | Port | Métriques |
|---|---|---|
| API | `8000` (`/metrics`) | `uploads_total`, `http_requests_total{route,code}`, `upload_bytes` |
| Worker | `9100` (`/metrics`) | `jobs_processed_total`, `jobs_failed_total`, `job_processing_seconds` |

## Configuration commune

| Variable | Défaut |
|---|---|
| `AWS_ENDPOINT_URL` | `http://floci:4566` |
| `AWS_DEFAULT_REGION` | `us-east-1` |
| `BUCKET_NAME` | `uploads` |
| `QUEUE_NAME` | `jobs` |
| `TABLE_NAME` | `results` |
| `METRICS_PORT` | `9100` (worker) |
| `APP_VERSION` | `dev` / `${TAG:-1.0.0}` (API) |
| `SECRETS_DIR` | `/run/secrets` |

**Secrets** : Docker secrets `aws_access_key_id` et `aws_secret_access_key` lus dans `/run/secrets/<nom>` en Swarm ; repli sur les variables d'environnement `AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY` en compose.