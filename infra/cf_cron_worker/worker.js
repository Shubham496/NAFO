/**
 * Cloudflare Worker Cron Trigger for TubeProject Instagram Publisher.
 *
 * Fires on a cron schedule (configured in wrangler.toml / Dashboard Triggers).
 * Before calling GitHub Actions, it checks `queues/social_queue.json` in R2:
 * - If 0 items are `queued` and due (`scheduled_at_utc <= now`), it skips
 *   the GitHub Actions dispatch completely (0 idle CI minutes burned).
 * - If >= 1 item is due, it dispatches `.github/workflows/social_publish.yml`
 *   via the GitHub Actions workflow_dispatch API.
 *
 * Required Worker Secret:
 *   GITHUB_DISPATCH_TOKEN  Fine-grained PAT with Actions: Read and write
 *                          scoped strictly to the target repository.
 *
 * Recommended Worker Binding (Dashboard -> Settings -> Bindings -> R2 Bucket):
 *   QUEUE_BUCKET           Bound to your R2 bucket containing queues/social_queue.json
 *
 * Optional Worker Vars (defaults match Shubham496/NAFO):
 *   QUEUE_KEY              Queue object key (default: "queues/social_queue.json")
 *   QUEUE_PUBLIC_URL       Optional public HTTPS fallback URL if QUEUE_BUCKET is unbound
 *   GITHUB_OWNER           Repository owner (default: "Shubham496")
 *   GITHUB_REPO            Repository name  (default: "NAFO")
 *   GITHUB_WORKFLOW        Workflow file    (default: "social_publish.yml")
 *   GITHUB_REF             Branch name      (default: "main")
 */

export default {
  async scheduled(event, env, ctx) {
    ctx.waitUntil(runTrigger(env, event.cron || "manual"));
  },

  async fetch() {
    return new Response(
      JSON.stringify({ ok: true, service: "nafo-ig-cron-trigger" }),
      { headers: { "content-type": "application/json" } }
    );
  },
};

async function readQueueJson(env) {
  const queueKey = env.QUEUE_KEY || "queues/social_queue.json";

  if (env.QUEUE_BUCKET) {
    const obj = await env.QUEUE_BUCKET.get(queueKey);
    if (!obj) {
      return null;
    }
    return JSON.parse(await obj.text());
  }

  if (env.QUEUE_PUBLIC_URL) {
    const resp = await fetch(env.QUEUE_PUBLIC_URL, {
      cf: { cacheTtl: 0 },
    });
    if (resp.status === 404) {
      return null;
    }
    if (!resp.ok) {
      throw new Error(`Queue URL fetch failed (${resp.status})`);
    }
    return resp.json();
  }

  return undefined;
}

function countDueItems(queue, nowMs) {
  const items = Array.isArray(queue?.items) ? queue.items : [];
  let due = 0;
  for (const item of items) {
    if (item?.ig_status !== "queued") {
      continue;
    }
    const dueMs = Date.parse(item.scheduled_at_utc || "");
    if (Number.isFinite(dueMs) && dueMs <= nowMs) {
      due += 1;
    }
  }
  return due;
}

async function runTrigger(env, source) {
  const queue = await readQueueJson(env);
  if (queue === null) {
    console.log(`Queue missing in R2 (trigger=${source}); skipping dispatch.`);
    return;
  }
  if (queue !== undefined) {
    const dueCount = countDueItems(queue, Date.now());
    if (dueCount === 0) {
      console.log(
        `No due Instagram items (trigger=${source}); skipping dispatch.`
      );
      return;
    }
    console.log(`Found ${dueCount} due Instagram item(s); dispatching workflow.`);
  }
  await dispatchWorkflow(env, source);
}

async function dispatchWorkflow(env, source) {
  const token = env.GITHUB_DISPATCH_TOKEN;
  if (!token) {
    throw new Error("Missing secret: GITHUB_DISPATCH_TOKEN");
  }

  const owner = env.GITHUB_OWNER || "Shubham496";
  const repo = env.GITHUB_REPO || "NAFO";
  const workflow = env.GITHUB_WORKFLOW || "social_publish.yml";
  const ref = env.GITHUB_REF || "main";

  const url =
    `https://api.github.com/repos/${owner}/${repo}` +
    `/actions/workflows/${workflow}/dispatches`;

  const resp = await fetch(url, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${token}`,
      Accept: "application/vnd.github+json",
      "X-GitHub-Api-Version": "2022-11-28",
      "User-Agent": "nafo-ig-cron-worker/1.0",
      "Content-Type": "application/json",
    },
    body: JSON.stringify({
      ref,
      inputs: { dry_run: "false" },
    }),
  });

  if (!resp.ok) {
    const body = await resp.text();
    throw new Error(
      `GitHub workflow_dispatch failed (${resp.status}) [${source}]: ${body}`
    );
  }

  console.log(
    `Dispatched ${owner}/${repo}/${workflow}@${ref} (trigger=${source})`
  );
}
