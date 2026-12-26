# Cloudflare Worker Cron Trigger (Instagram `publish-due`)

Triggers GitHub Actions `.github/workflows/social_publish.yml` via `workflow_dispatch` every 15 minutes (`*/15 * * * *`), replacing GitHub's best-effort `schedule` cron which can silently skip or delay runs by hours.

Cost: **$0/month** on Cloudflare Workers Free tier (96 runs/day vs. 100,000 free requests/day).

---

## Step 1: Create a minimal-scope GitHub token

1. GitHub → **Settings** → **Developer settings** → **Personal access tokens** → **Fine-grained tokens** → **Generate new token**.
2. **Token name:** `nafo-ig-cron-dispatch`
3. **Expiration:** 90 days or 1 year (set a reminder to rotate).
4. **Repository access:** **Only select repositories** → `Shubham496/NAFO`.
5. **Repository permissions:** **Actions** → **Read and write** *(leave everything else No access)*.
6. Copy the generated token.

---

## Step 2: Deploy the Worker (Dashboard — no CLI needed)

1. Open **Cloudflare Dashboard** → **Workers & Pages** → **Create application** → **Start with Hello World!**.
2. Name it `nafo-ig-cron-trigger` and click **Deploy**.
3. Click **Edit code**, replace the contents with [`worker.js`](worker.js), and click **Deploy**.
4. Go to **Settings** → **Variables and Secrets** → **Add**:
   - **Type:** **Secret**
   - **Variable name:** `GITHUB_DISPATCH_TOKEN`
   - **Value:** paste the GitHub token from Step 1.
   - Click **Save and deploy**.
5. Go to **Settings** → **Bindings** → **Add** → **R2 bucket** (enables the smart due-item check — **0** GitHub Actions runs when nothing is due!):
   - **Variable name:** `QUEUE_BUCKET`
   - **R2 bucket:** select your existing TubeProject R2 bucket.
   - Click **Deploy**.
6. Go to **Settings** → **Trigger Events** → **Cron Triggers** → **Add Cron Trigger**:
   - Schedule: `*/15 * * * *` (or every `10`–`20` minutes)
   - Click **Add Trigger**.

*(Alternative CLI deploy: `npx wrangler deploy` inside `infra/cf_cron_worker/`, then `npx wrangler secret put GITHUB_DISPATCH_TOKEN`.)*

---

## Step 3: Verify

1. In Cloudflare Worker → **Settings** → **Trigger Events**, wait for the next 15-minute mark (or test via **Logs**).
2. In GitHub → **Actions** → **Instagram Scheduled Publisher**, confirm a new run appears with trigger **`Manually run by <your-user>`** (API dispatch).
3. Once confirmed reliable for a day, you can optionally remove the `schedule:` block from `.github/workflows/social_publish.yml` so only the Worker triggers it.
