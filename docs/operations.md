# Operations

## On one server

Point your domain at the server, then set `SITE_ADDRESS=your.domain` and `COOKIE_SECURE=true` in `.env`. Caddy obtains the
certificate. Add the domain under Firebase Authentication, Settings, Authorized domains. Register
`https://your.domain/api/billing/webhook` in Razorpay for `payment.captured`, `order.paid` and `payment.failed`, using the
same secret as `RAZORPAY_WEBHOOK_SECRET`.

### Back up and restore

Do both from Git Bash or Linux. PowerShell can damage binary output.

```bash
docker compose exec -T postgres pg_dump -U askora -Fc askora > askora.dump
docker compose exec -T postgres pg_restore -U askora -d askora --clean --if-exists < askora.dump
```

Uploaded files are in the `files` volume and need their own backup. Document vectors can be rebuilt by uploading again.

## On Google Cloud

1. Create a project, a PostgreSQL database with the `pgvector` extension available, and Redis. Run
   `deploy/postgres/cloud.sql` once to create the four service logins. PDF search uses PostgreSQL here instead of Qdrant.
2. Set `PROJECT_ID`, `REGION` and the secret values as environment variables, then run `deploy/bootstrap.sh`.
3. In `infra`, copy `example.tfvars` to `terraform.tfvars`, fill it in, and run
   `terraform init -backend-config="bucket=YOUR_PROJECT-tfstate"`, `terraform plan` and `terraform apply`.
   The first apply uses Google's sample image, which the next step replaces.
4. Run `deploy/deploy.sh` with the Firebase values set. It migrates the database before updating any service.
5. For automatic releases from `main`, add the repository variables named in `.github/workflows/ci.yml`.

To roll back, run `deploy.sh` from the earlier revision, or move traffic to the previous Cloud Run revision.

## Things to watch

| Check | How |
|---|---|
| Charges never settled | `SELECT * FROM auth.credit_reservations WHERE status = 'reserved' AND created_at < now() - interval '15 minutes'` |
| Paid orders without credits | Paid rows in `billing.payments` whose `order_id` is not a key in `auth.credit_grants` |
| Failed settlement or cleanup | Log messages `settlement failed` and `asset cleanup failed` |
| Store health | `POST /internal/keepalive` on the agent, called daily by Cloud Scheduler |

An unsettled charge means a service stopped mid-answer. It is refunded after an hour, when its owner next opens the app.
Rows that stay in `chat.pending_cleanups` for more than a day mean the agent cannot remove files. Logs
hold request IDs, routes and timings, but no prompts, tokens or document text.
