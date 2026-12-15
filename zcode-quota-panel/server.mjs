// Panel local de cuota de ZCode.
// Uso: node server.mjs   ->   http://127.0.0.1:4780

import http from "node:http";
import fs from "node:fs";
import path from "node:path";
import crypto from "node:crypto";
import { fileURLToPath } from "node:url";

import { loadAuthMaterial } from "./lib/creds.mjs";
import {
  getStartPlanBalance,
  getBillingCurrent,
  getSubscriptionList,
  getCodingPlanQuota,
  getResetStatus,
  useReset,
  requestResetOpportunity,
  latestBalanceFromLogs,
} from "./lib/api.mjs";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const PORT = Number(process.env.PORT || 4780);
const HOST = "127.0.0.1";

const RESET_TYPE_GUESS = "FIVE_HOUR";

function json(res, status, payload) {
  const body = JSON.stringify(payload, null, 2);
  res.writeHead(status, {
    "content-type": "application/json; charset=utf-8",
    "cache-control": "no-store",
  });
  res.end(body);
}

function newIdempotencyKey() {
  return crypto.randomUUID().replace(/-/g, "").slice(0, 32);
}

function normalizeBalance(result) {
  const data = result?.json?.data;
  if (!data) return null;

  const now = Date.now();
  const plan = (data.plans ?? []).find((p) => (p.status ?? "").toLowerCase() === "active") ?? null;

  const balances = (data.balances ?? []).map((b) => {
    const total = Number(b.total_units ?? 0);
    const used = Number(b.used_units ?? 0);
    const remaining = Number(b.remaining_units ?? total - used);
    return {
      model: b.show_name ?? b.entitlement_id ?? "modelo",
      total,
      used,
      remaining,
      percentUsed: total > 0 ? Math.min(100, (used / total) * 100) : 0,
      periodEnd: b.period_end ? b.period_end * 1000 : null,
      expiresAt: b.expires_at ? b.expires_at * 1000 : null,
      msToPeriodEnd: b.period_end ? b.period_end * 1000 - now : null,
    };
  });

  return {
    source: "api",
    serverTime: data.server_time ? data.server_time * 1000 : null,
    plan: plan
      ? {
          name: plan.name ?? null,
          id: plan.plan_id ?? null,
          description: plan.description ?? null,
          status: plan.status ?? null,
          startsAt: plan.starts_at ? plan.starts_at * 1000 : null,
          endsAt: plan.ends_at ? plan.ends_at * 1000 : null,
          entitlements: (plan.entitlements ?? []).map((e) => ({
            model: e.show_name ?? null,
            grantUnits: e.grant_units ?? null,
            period: e.period ?? null,
          })),
        }
      : null,
    balances,
    raw: data,
  };
}

function normalizeFromLog(log) {
  if (!log) return null;
  const now = Date.now();
  const plan = (log.plans ?? []).find((p) => (p.status ?? "").toLowerCase() === "active") ?? null;
  return {
    source: "log",
    serverTime: log.capturedAt ?? null,
    logFile: log.logFile,
    plan: plan
      ? {
          name: plan.name ?? null,
          id: plan.plan_id ?? null,
          description: plan.description ?? null,
          status: plan.status ?? null,
          startsAt: plan.starts_at ? plan.starts_at * 1000 : null,
          endsAt: plan.ends_at ? plan.ends_at * 1000 : null,
          entitlements: (plan.entitlements ?? []).map((e) => ({
            model: e.show_name ?? null,
            grantUnits: e.grant_units ?? null,
            period: e.period ?? null,
          })),
        }
      : null,
    balances: (log.balances ?? []).map((b) => {
      const total = Number(b.total_units ?? 0);
      const used = Number(b.used_units ?? 0);
      const remaining = Number(b.remaining_units ?? total - used);
      return {
        model: b.show_name ?? "modelo",
        total,
        used,
        remaining,
        percentUsed: total > 0 ? Math.min(100, (used / total) * 100) : 0,
        periodEnd: b.period_end ? b.period_end * 1000 : null,
        expiresAt: b.expires_at ? b.expires_at * 1000 : null,
        msToPeriodEnd: b.period_end ? b.period_end * 1000 - now : null,
      };
    }),
  };
}

async function buildState() {
  const auth = loadAuthMaterial();

  const [balance, subs, quota, reset] = await Promise.all([
    getStartPlanBalance(auth).catch((e) => ({ status: 0, json: null, text: String(e), error: true })),
    getSubscriptionList(auth).catch(() => ({ json: null })),
    getCodingPlanQuota(auth).catch(() => ({ json: null })),
    getResetStatus(auth).catch((e) => ({ status: 0, json: null, text: String(e), error: true })),
  ]);

  let balanceView = normalizeBalance(balance);
  let balanceError = null;
  if (!balanceView) {
    balanceError = {
      status: balance.status ?? null,
      code: balance.json?.code ?? null,
      message: balance.json?.msg ?? balance.text?.slice(0, 300) ?? "sin respuesta",
    };
    balanceView = normalizeFromLog(latestBalanceFromLogs());
    if (balanceView) balanceView.fallbackReason = balanceError;
  }

  const subscriptionCount = Array.isArray(subs?.json?.data) ? subs.json.data.length : null;

  return {
    generatedAt: Date.now(),
    account: {
      userId: auth.jwtClaims?.sub ?? auth.userInfo?.user_id ?? null,
      provider: auth.activeProvider,
      userInfo: auth.userInfo,
    },
    balance: balanceView,
    balanceError,
    codingPlan: {
      subscriptions: subscriptionCount,
      subscriptionsRaw: subs?.json?.data ?? null,
      quota: quota?.json ?? null,
      hasCodingPlan: (subscriptionCount ?? 0) > 0,
    },
    reset: {
      httpStatus: reset.status ?? null,
      code: reset.json?.code ?? null,
      message: reset.json?.msg ?? reset.text?.slice(0, 300) ?? null,
      availableFiveHour: reset.json?.data?.available_five_hour_resets ?? null,
      availableWeek: reset.json?.data?.available_week_resets ?? null,
      supported: reset.ok === true && reset.json?.code === 0,
    },
    warnings: auth.decryptionErrors ?? [],
  };
}

function readBody(req) {
  return new Promise((resolve, reject) => {
    let raw = "";
    req.on("data", (chunk) => {
      raw += chunk;
      if (raw.length > 1_000_000) reject(new Error("body demasiado grande"));
    });
    req.on("end", () => {
      try {
        resolve(raw ? JSON.parse(raw) : {});
      } catch (e) {
        reject(e);
      }
    });
    req.on("error", reject);
  });
}

const server = http.createServer(async (req, res) => {
  const url = new URL(req.url ?? "/", `http://${HOST}:${PORT}`);

  try {
    if (req.method === "GET" && (url.pathname === "/" || url.pathname === "/index.html")) {
      const html = fs.readFileSync(path.join(__dirname, "public", "index.html"), "utf8");
      res.writeHead(200, { "content-type": "text/html; charset=utf-8", "cache-control": "no-store" });
      res.end(html);
      return;
    }

    if (req.method === "GET" && url.pathname === "/api/state") {
      json(res, 200, await buildState());
      return;
    }

    if (req.method === "POST" && url.pathname === "/api/reset/status") {
      const auth = loadAuthMaterial();
      const r = await getResetStatus(auth);
      json(res, 200, { status: r.status, body: r.json ?? r.text });
      return;
    }

    if (req.method === "POST" && url.pathname === "/api/reset/use") {
      const body = await readBody(req);
      const auth = loadAuthMaterial();
      const resetType = body.resetType === "WEEK" ? "WEEK" : RESET_TYPE_GUESS;
      const idempotencyKey = body.idempotencyKey || newIdempotencyKey();
      const r = await useReset(auth, { idempotencyKey, resetType });
      json(res, 200, { status: r.status, resetType, idempotencyKey, body: r.json ?? r.text });
      return;
    }

    if (req.method === "POST" && url.pathname === "/api/reset/opportunity") {
      const body = await readBody(req);
      const auth = loadAuthMaterial();
      const idempotencyKey = body.idempotencyKey || newIdempotencyKey();
      const r = await requestResetOpportunity(auth, { idempotencyKey });
      json(res, 200, { status: r.status, idempotencyKey, body: r.json ?? r.text });
      return;
    }

    json(res, 404, { error: "not_found" });
  } catch (e) {
    json(res, 500, { error: e.message, stack: e.stack });
  }
});

server.listen(PORT, HOST, () => {
  console.log(`\n  ZCode Quota Panel  ->  http://${HOST}:${PORT}\n`);
});
