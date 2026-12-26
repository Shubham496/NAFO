/**
 * Cloudflare Worker Cron Trigger for TubeProject Instagram Publisher.
 *
 * Fires every 15 minutes (configured in wrangler.toml / Dashboard Triggers)
 * and dispatches `.github/workflows/social_publish.yml` via the GitHub
 * Actions workflow_dispatch API, bypassing GitHub's unreliable schedule cron.
 *
 * Required Worker Secret:
 *   GITHUB_DISPATCH_TOKEN  Fine-grained PAT with Actions: Read and write
 *                          scoped strictly to the target repository.
 *
 * Optional Worker Vars (defaults match Shubham496/NAFO):
 *   GITHUB_OWNER           Repository owner (default: "Shubham496")
 *   GITHUB_REPO            Repository name  (default: "NAFO")
 *   GITHUB_WORKFLOW        Workflow file    (default: "social_publish.yml")
 *   GITHUB_REF             Branch name      (default: "main")
 */

export default {
  async scheduled(event, env, ctx) {
    ctx.waitUntil(dispatchWorkflow(env, event.cron || "manual"));
  },

  async fetch() {
    return new Response(
      JSON.stringify({ ok: true, service: "nafo-ig-cron-trigger" }),
      { headers: { "content-type": "application/json" } }
    );
  },
};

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
