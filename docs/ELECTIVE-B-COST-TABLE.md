# Elective B: Monthly Cost Table & Scaling Plan (1,500 → 5,000 Requests/Month)

## 1. Monthly Operating Cost at 1,500 Requests/Month

**Assumptions:** 1,500 incoming requests/month (~50/day); 2 lightweight LLM calls per request (extraction + grounded reply framing ≈ 1,150 total tokens/req = ~1.73M tokens/mo); hosted on 1 small cloud VM with TLS, daily backups, and alerting. *(If run on existing on-premise hardware with local Ollama `gemma4:e2b`, LLM API cost drops to \$0 while hardware/power replaces VM hosting.)*

| Cost Item | Basis (1,500 req/mo) | USD / mo | THB / mo (@ ฿35) |
|---|---|---|---|
| **App & API Hosting** | 1 small cloud VM (2 vCPU, 2 GB RAM, TLS + proxy) | \$15.00 | ฿525 |
| **Managed LLM API** | Lightweight model (~1.35M input + ~0.38M output tokens) | \$0.50 | ฿18 |
| **Storage & Backups** | 20 GB SSD + daily encrypted DB snapshots | \$3.00 | ฿105 |
| **Monitoring & Alerts** | Uptime check, API-outage & staff-approval alerts | \$5.00 | ฿175 |
| **Maintenance Buffer** | TLS/security updates (excludes initial build) | \$10.00 | ฿350 |
| **Total (1,500 req/mo)** | | **\$33.50** | **~฿1,173** |
| **Cost per Request** | \$33.50 ÷ 1,500 | **\$0.022** | **~฿0.78** |

AI tokens represent **<2%** of monthly cost (~฿18/mo); fixed hosting and reliability tooling dominate.

---

## 2. Reply to Khun Chan — Question 3 (Scaling to 5,000 Requests/Month)

> **3. What changes if volume grows to 5,000 requests/month?**  
> At 5,000 requests/month (~3.3× volume), **monthly cost increases only moderately to ~฿1,900–฿2,300/month (\$54–\$66)**, which lowers unit cost to **~฿0.38–฿0.46 per request** because fixed hosting is spread across more inquiries (AI usage rises from ~฿18 to ~฿60/month).
>
> To keep replies fast and reliable at 5,000 requests/month (~165/day with peak bursts), we need to add four upgrades:
> 1. **Managed database & request queue (~+฿525/mo):** Today, requests wait in a single-file database queue while checking availability and calling the AI. At higher traffic, a managed database plus background queue prevents slowdowns during peak hours.
> 2. **Automatic outbound quote delivery (~+฿175–฿350/mo):** Add direct push delivery (LINE OA / WhatsApp / chat webhook) so staff-approved quotes reach customers automatically instead of relying on web polling.
> 3. **Rate caching & outage alerts (included in monitoring):** Caching daily rental rates cuts internal API calls by ~40%, and instant alerts notify staff within 1 minute if the availability system goes down.
> 4. **Individual staff logins & rate limiting:** Replace the single shared staff password with per-staff accounts for clear approval accountability, and throttle chat spam.

