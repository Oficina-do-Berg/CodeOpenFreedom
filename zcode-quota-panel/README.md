# ZCode Quota Panel

Panel local (sin dependencias) para ver la cuota real de ZCode / Z.ai y consultar o
usar los tickets de reset que ofrece el servidor.

## Cómo se usa

```bash
node server.mjs
```

o doble clic en `abrir-panel.cmd`.

Abre <http://127.0.0.1:4780>. El panel:

- Descifra tus propias credenciales de `~/.zcode/v2/credentials.json`
  (la clave sale del Administrador de credenciales de Windows).
- Consulta el balance del Start Plan (`Today's balance`).
- Consulta si tu cuenta tiene Coding Plan y si hay tickets de reset.
- Permite usar un reset de 5 horas o semanal **solo si existen tickets**.

No modifica archivos de ZCode ni el `app.asar`. Solo hace requests HTTP a la API
oficial con tus credenciales, igual que la app.

## Lo que se verificó en esta instalación (ZCode Desktop 4.0.0)

| Dato | Valor |
|---|---|
| Plan activo | `ZCode Start Plan` (`zcode-v3-start-plan-0817`) |
| Tipo | Trial de 5 días naturales |
| Cuota | GLM-5.4: 3.000.000 tokens/día · GLM-5.3-Flash: 5.000.000 tokens/día |
| Inicio | 2026-11-24 23:24 UTC |
| Fin del trial | 2026-11-29 15:59:59 UTC |
| Ciclo diario | 16:00 UTC → 15:59:59 UTC (00:00 hora de China) |
| Suscripciones Coding Plan | `[]` (ninguna) |
| `/api/monitor/usage/quota/limit` | `{"code":500,"msg":"当前用户不存在coding plan"}` |
| `/api/v1/coding-plan/reset/status` | `403 {"code":3101,"msg":"coding plan is required"}` |

### Conclusión

El `Today's balance` que se agota **no es** el límite de Coding Plan: es el trial
gratuito del Start Plan. Ese límite:

1. Es **server-side**: no hay archivo local ni flag que lo reinicie.
2. **No tiene reset manual**. El sistema `coding-plan/reset` (tickets de 5 h y
   semanales) existe solo para suscriptores de Coding Plan.
3. Se **reinicia solo** todos los días a las 16:00 UTC (00:00 en China).
4. Tiene **dos cuotas separadas**: si GLM-5.4 está al 93 %, GLM-5.3-Flash
   conserva sus 5M diarios.

Si querés reset manual con botón, la única vía real es pasar a un Coding Plan:
ahí sí aparecen los tickets y el botón de la app funciona.

## Por qué se gasta tan rápido

Medición del propio ZCode (`~/.zcode/cli/rollout/model-io-*.jsonl`):

- 4 requests → `inputTokens: 61.789`, `outputTokens: 27`, `cacheRead: 30.784`.
- Promedio: **~15.400 tokens de entrada por request**, aunque la respuesta sea
  de una línea.

Ese costo fijo es el system prompt del agente + skills + AGENTS.md. Con 3M/día
son ~190 requests si el contexto se mantiene corto, y muchos menos si la
conversación crece (el historial se reenvía en cada turno).

Palancas concretas para estirar la cuota:

- Cambiar a **GLM-5.3-Flash** (5M/día independientes).
- Cerrar tareas viejas: cada hilo largo reenvía todo su historial.
- Desactivar skills/plugins que no uses (se inyectan en el prompt).
- Evitar pedidos que obliguen a leer archivos enormes en cada turno.

## Repos que intentan resetear la cuota (con botón o automático)

| Repo | Qué hace |
|---|---|
| `genevatrkassulkusc82-collab/zcode-proxy` | Multi-cuenta + OAuth + `reset/status` y `reset/use` con botón en su panel. |
| `KilimcininKorOglu/zcode-api` | Auto-reset de plan vía `ZCODE_PLAN_AUTO_RESET`. |
| `BaconWappedBitcoin/zcode-desktop-bridge` | Puente al desktop que expone los quota resets. |
| `LogicIncZo/zai-usage` | Gestión de reset packs. |
| `Suppressor72/subscription-monitor` | Solo lectura de `reset/status` (no canjea). |
| `apissaj/zcode-gateway` | Gateway con endpoint de balance. |
| `zhu748/zhipu` | Fork de la CLI alineado a la versión con reset. |
| `zai-org/ZCode` | Código oficial: `packages/services/src/usage-stats/providers/bigmodelUsageQuotaProvider.ts`. |

Todos dependen de lo mismo: **que la cuenta tenga tickets de reset**. Sin
Coding Plan, ninguno puede reiniciar nada.

## Endpoints que usa el panel

```
GET  https://zcode.z.ai/api/v1/zcode-plan/billing/balance?app_version=4.0.0
GET  https://zcode.z.ai/api/v1/coding-plan/reset/status
POST https://zcode.z.ai/api/v1/coding-plan/reset/use
POST https://zcode.z.ai/api/v1/coding-plan/reset/opportunity
GET  https://api.z.ai/api/biz/subscription/list
GET  https://api.z.ai/api/monitor/usage/quota/limit
```

Headers del reset (extraídos de `out/host/index.js`):

```
Authorization: Bearer <zcodejwttoken>
X-Bigmodel-Authorization: <oauth:zai:access_token>    (sin "Bearer")
Bigmodel-Target-Type: PERSONAL
```
