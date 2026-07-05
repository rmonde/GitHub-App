# GitHub Enterprise Branch & PR Dashboard — Solution Architecture

## Problem Statement

15+ GitHub Enterprise repositories generate stale branches and abandoned PRs across developer and QE teams. There is no centralized, non-technical view to track ownership, age, and status.

---

## Solution Overview

A serverless Azure-hosted dashboard that pulls data from GitHub Enterprise via REST API, caches it in Azure Table Storage, and serves it through a read-only web UI usable by anyone — developers, QEs, and product owners alike.

---

## Architecture Diagram

```
                        ┌──────────────────────────────────────┐
                        │         GitHub Enterprise            │
                        │  Repos / Branches / Pull Requests    │
                        └──────────────┬───────────────────────┘
                                       │ REST API (PAT / GitHub App)
                                       ▼
                        ┌──────────────────────────────────────┐
                        │        Azure Function App            │
                        │  (Consumption Plan — Python 3.11)    │
                        │                                      │
                        │  ┌─────────────┐  ┌──────────────┐  │
                        │  │ HTTP Funcs  │  │ Timer Func   │  │
                        │  │ /api/repos  │  │ RefreshCache │  │
                        │  │ /api/branch │  │ (every 30m)  │  │
                        │  │ /api/prs    │  └──────────────┘  │
                        │  └──────┬──────┘                    │
                        └─────────┼────────────────────────────┘
                                  │ Read/Write
                    ┌─────────────▼──────────────┐
                    │    Azure Table Storage      │
                    │  (Cache: branches, PRs)     │
                    └────────────────────────────┘
                          │
              ┌───────────▼──────────────────┐
              │    Azure Static Web App       │
              │  (HTML + Vanilla JS)          │
              │  Filterable dashboard UI      │
              └───────────────────────────────┘
                          │
              ┌───────────▼──────────────────┐
              │    Azure Key Vault            │
              │  GitHub PAT / App secret      │
              └───────────────────────────────┘
                          │
              ┌───────────▼──────────────────┐
              │   Azure Application Insights  │
              │   (Monitoring + alerting)     │
              └───────────────────────────────┘
```

---

## Component Breakdown

### 1. Azure Static Web App
- Hosts the single-page dashboard (HTML + JS, no framework required)
- Built-in CDN, HTTPS, custom domain support
- Can be protected with Azure AD authentication (free tier supports it)
- Proxies `/api/*` calls to the Function App (built-in routing in SWA)

### 2. Azure Function App (Consumption Plan)
Four functions:

| Function | Trigger | Purpose |
|---|---|---|
| `GetRepos` | HTTP GET `/api/repos` | Returns list of all repos from cache |
| `GetBranches` | HTTP GET `/api/branches?repo=X` | Returns branches for one or all repos |
| `GetPullRequests` | HTTP GET `/api/pullrequests?repo=X` | Returns PRs for one or all repos |
| `RefreshCache` | Timer (every 30 min) | Fetches fresh data from GitHub Enterprise, writes to Table Storage |

### 3. Azure Table Storage
- Two tables: `Branches` and `PullRequests`
- Partition key = repository name, Row key = branch/PR ID
- TTL managed by the refresh function (overwrites on each run)
- Avoids GitHub API rate limits on every page load

### 4. Azure Key Vault
- Stores the GitHub Enterprise PAT (or GitHub App private key)
- Function App accesses it via Managed Identity — no secrets in code or config files

### 5. Application Insights
- Function invocation logs, error tracking, latency monitoring
- Set alert if RefreshCache fails 3x in a row

---

## GitHub Enterprise API Details

Base URL: `https://<your-ghe-hostname>/api/v3`

Key endpoints used:

```
GET /orgs/{org}/repos?per_page=100          # List all repos
GET /repos/{org}/{repo}/branches?per_page=100  # Branches per repo
GET /repos/{org}/{repo}/commits/{branch}       # Last commit date + author
GET /repos/{org}/{repo}/pulls?state=open&per_page=100  # Open PRs
```

Authentication: `Authorization: Bearer <PAT>` header
Required PAT scopes: `repo` (read) — or narrower `read:repo` if using fine-grained PAT.

---

## Staleness Rules

| Object | Rule | Label |
|---|---|---|
| Branch | Last commit > 90 days | 🔴 Stale |
| Branch | Last commit 30–90 days | 🟡 Aging |
| Branch | Last commit < 30 days | 🟢 Active |
| PR | No activity > 30 days | 🔴 Abandoned |
| PR | No activity 7–30 days | 🟡 Idle |
| PR | Activity < 7 days | 🟢 Active |

All thresholds are configurable via Function App environment variables.

---

## Security Considerations

- GitHub PAT stored in Key Vault, never in app config or source code
- Function App uses System-Assigned Managed Identity to access Key Vault
- Static Web App can optionally be locked down with Azure AD (EasyAuth) so only org members can view
- All traffic over HTTPS; CORS restricted to SWA domain only

---

## Folder Structure

```
github-dashboard/
├── architecture.md              ← This document
├── terraform/
│   ├── main.tf                  ← All Azure resources
│   ├── variables.tf
│   ├── outputs.tf
│   └── providers.tf
├── backend/
│   ├── host.json
│   ├── requirements.txt
│   ├── shared/
│   │   ├── github_client.py     ← GitHub Enterprise API client
│   │   └── table_storage.py     ← Azure Table Storage helper
│   ├── GetRepos/
│   │   ├── __init__.py
│   │   └── function.json
│   ├── GetBranches/
│   │   ├── __init__.py
│   │   └── function.json
│   ├── GetPullRequests/
│   │   ├── __init__.py
│   │   └── function.json
│   └── RefreshCache/
│       ├── __init__.py
│       └── function.json
└── frontend/
    ├── index.html               ← Single-page dashboard
    ├── app.js                   ← All UI logic
    └── staticwebapp.config.json ← SWA routing config
```

---

## Deployment Steps

1. `cd terraform && terraform init && terraform apply` — provisions all Azure resources
2. Set GitHub PAT in Key Vault secret named `github-pat`
3. `cd backend && func azure functionapp publish <function-app-name>` — deploys functions
4. Push `frontend/` to the SWA-linked GitHub repo branch (SWA auto-deploys via GitHub Actions)

---

## Cost Estimate (per month, light usage)

| Resource | SKU | Est. Cost |
|---|---|---|
| Static Web App | Free tier | $0 |
| Function App | Consumption (first 1M free) | ~$0 |
| Storage Account | LRS, minimal data | < $1 |
| Key Vault | Standard | < $1 |
| Application Insights | Pay-as-you-go | < $2 |
| **Total** | | **< $5/month** |
