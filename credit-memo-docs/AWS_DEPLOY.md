# AWS_DEPLOY.md — Optional final phase (Phase 9)

> **Only after Phases 0–8 pass locally.** This turns the local service into a
> deployed one. Anything needing your AWS credentials is a step YOU run — the
> agent cannot access your AWS account.

## What changes from local

| Local (Phases 0–8) | AWS (Phase 9) |
|--------------------|---------------|
| SQLite file        | RDS PostgreSQL |
| API key in .env    | Secrets Manager |
| Runs on your machine | ECS Fargate container |
| Manual run         | GitHub Actions on push |

## Order of operations

1. **RDS PostgreSQL** — create a small instance (db.t4g.micro, single-AZ). Change
   the app's DB connection to read a connection string from an env var. Same SQL;
   just a different driver/URL.

2. **Secrets Manager** — store the LLM API key and DB credentials. The Fargate
   task reads them at runtime. No secrets in the image.

3. **ECR** — the container registry. Build the image, tag it, push it. (On Apple
   Silicon, build `--platform linux/amd64`.)

4. **ECS Fargate** — a cluster, a task definition pointing at the ECR image
   (port 8000, a task role with least-privilege), and a service (desired count 1)
   in your VPC. Front with an ALB for a stable URL.

5. **GitHub Actions CI/CD** — workflow on push to main:
   `test → build image → push to ECR → update ECS service`. Tests gate the
   deploy. Store AWS creds as GitHub repository secrets.

## Networking gotcha (the one that trips everyone)

The RDS security group must allow inbound port 5432 **from the Fargate service's
security group**. If the app can't reach the DB, this is almost always why.

## Cost note

Small footprint: Fargate + a micro RDS + minimal traffic runs on the order of a
few tens of dollars a month. **Tear it down** (`terraform destroy` or delete the
service + RDS) when you're not demoing — that's where the cost is.

## Truth-in-resume note

Only put "deployed on AWS with CI/CD" on your resume once this phase actually
runs. Until then, the local Docker version is real and the AWS layer is
"designed," not "deployed." Keep the claim honest.
