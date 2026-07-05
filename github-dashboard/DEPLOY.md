# Deployment Guide — GitHub Enterprise Branch & PR Dashboard

Run every command from the `github-dashboard/` folder unless told otherwise.

---

## What you need before starting

| Item | Status |
|---|---|
| Azure CLI (`az --version`) | ✅ installed |
| Terraform (`terraform --version`) | ✅ installed |
| Azure Functions Core Tools | ❌ install in Step 1 |
| GitHub Enterprise PAT | ❌ create in Step 2 |
| GitHub repo for this project | needed for SWA auto-deploy |

---

## Step 1 — Install Azure Functions Core Tools

**macOS (Homebrew):**
```bash
brew tap azure/functions
brew install azure-functions-core-tools@4
```

**Windows (npm):**
```bash
npm install -g azure-functions-core-tools@4 --unsafe-perm true
```

**Ubuntu/Debian:**
```bash
curl https://packages.microsoft.com/keys/microsoft.asc | gpg --dearmor > microsoft.gpg
sudo mv microsoft.gpg /etc/apt/trusted.gpg.d/microsoft.gpg
sudo sh -c 'echo "deb [arch=amd64] https://packages.microsoft.com/repos/microsoft-ubuntu-$(lsb_release -cs)-prod $(lsb_release -cs) main" > /etc/apt/sources.list.d/dotnetdev.list'
sudo apt-get update && sudo apt-get install azure-functions-core-tools-4
```

Verify:
```bash
func --version   # should print 4.x.x
```

---

## Step 2 — Create a GitHub Enterprise PAT

1. Open your GitHub Enterprise instance in a browser
2. Go to **Settings → Developer settings → Personal access tokens → Fine-grained tokens** (or classic tokens)
3. Click **Generate new token**
4. Set expiry to **90 days** (or your org's policy)
5. Select these scopes:

   **Classic PAT:**
   - ✅ `repo` (full — needed to read branches and PRs)

   **Fine-grained PAT (preferred):**
   - Repository access: **All repositories** (or select specific ones)
   - Permissions:
     - Contents: **Read-only**
     - Metadata: **Read-only**
     - Pull requests: **Read-only**

6. Click **Generate token** and **copy it immediately** — you won't see it again

---

## Step 3 — Fill in your values

Open `terraform/variables.tf` and note the two variables you must set at apply time:

| Variable | Description | Example |
|---|---|---|
| `github_enterprise_hostname` | Your GHE hostname | `github.acme.com` |
| `github_org` | Your GitHub org name | `acme-corp` |

You'll pass these on the command line in Step 5 — no file editing needed.

---

## Step 4 — Log in to Azure and confirm subscription

```bash
# Already logged in — just confirm you're on the right subscription
az account show --query "{subscription:name, id:id}" -o table

# If you need to switch subscriptions:
az account set --subscription "<subscription-name-or-id>"
```

---

## Step 5 — Deploy Azure infrastructure with Terraform

```bash
cd terraform

terraform init

terraform plan \
  -var="github_enterprise_hostname=<YOUR_GHE_HOSTNAME>" \
  -var="github_org=<YOUR_ORG_NAME>" \
  -var="location=eastus" \
  -var="environment=prod"

# Review the plan — it will create ~9 resources
# Then apply:

terraform apply \
  -var="github_enterprise_hostname=<YOUR_GHE_HOSTNAME>" \
  -var="github_org=<YOUR_ORG_NAME>" \
  -var="location=eastus" \
  -var="environment=prod"
```

Type `yes` when prompted.

**Save the outputs** — you'll need them in later steps:
```
function_app_name             = "func-ghubdash-prod-xxxxxx"
static_web_app_hostname       = "lively-ocean-xxxxxx.azurestaticapps.net"
static_web_app_api_key        = "<sensitive — run: terraform output static_web_app_api_key>"
key_vault_name                = "kv-ghubdash-prod-xxxxxx"
```

To get the sensitive API key:
```bash
terraform output static_web_app_api_key
```

---

## Step 6 — Store the GitHub PAT in Key Vault

```bash
# Replace <KV_NAME> with your key_vault_name output
# Replace <YOUR_PAT> with the token from Step 2

az keyvault secret set \
  --vault-name <KV_NAME> \
  --name "github-pat" \
  --value "<YOUR_PAT>"
```

Verify it's stored:
```bash
az keyvault secret show --vault-name <KV_NAME> --name "github-pat" --query "value" -o tsv
```

---

## Step 7 — Deploy the Azure Function App

```bash
# From the github-dashboard/ root

cd backend

# Install Python dependencies locally for packaging
pip install -r requirements.txt --target=".python_packages/lib/site-packages"

# Deploy to Azure (replace <FUNC_APP_NAME> with function_app_name output)
func azure functionapp publish <FUNC_APP_NAME> --python

cd ..
```

This will package and upload all four functions. Expect it to take ~2 minutes.

**Verify functions are running:**
```bash
az functionapp function list \
  --name <FUNC_APP_NAME> \
  --resource-group <RESOURCE_GROUP_NAME> \
  --query "[].{name:name, invokeUrl:invokeUrlTemplate}" \
  -o table
```

---

## Step 8 — Trigger the first cache refresh

Don't wait 30 minutes — run it manually now:

```bash
# Get the Function App's default host key
FUNC_KEY=$(az functionapp keys list \
  --name <FUNC_APP_NAME> \
  --resource-group <RESOURCE_GROUP_NAME> \
  --query "functionKeys.default" -o tsv)

# Trigger RefreshCache manually via HTTP
curl -X POST \
  "https://<FUNC_APP_NAME>.azurewebsites.net/admin/functions/RefreshCache" \
  -H "x-functions-key: $FUNC_KEY" \
  -H "Content-Type: application/json" \
  -d "{}"
```

Check logs to confirm it ran:
```bash
az webapp log tail --name <FUNC_APP_NAME> --resource-group <RESOURCE_GROUP_NAME>
```

Look for: `Cache refresh completed successfully for N repos`

---

## Step 9 — Deploy the frontend to Static Web App

### Option A — Via GitHub Actions (recommended)

1. Push this entire `github-dashboard/` project to a GitHub repository (can be a private repo on GitHub.com or your GHE)

2. Get your SWA deployment token:
   ```bash
   # Already captured in Step 5, or run:
   terraform output static_web_app_api_key
   ```

3. In your GitHub repo, go to **Settings → Secrets and variables → Actions** and add:
   - Name: `AZURE_STATIC_WEB_APPS_API_TOKEN`
   - Value: the token from above

4. Add the workflow file (already created at `.github/workflows/deploy-swa.yml`) — push it and the frontend deploys automatically on every push to `main`.

### Option B — Manual deploy via SWA CLI

```bash
npm install -g @azure/static-web-apps-cli

swa deploy ./frontend \
  --deployment-token <SWA_API_KEY> \
  --env production
```

---

## Step 10 — Open the dashboard

```bash
# Print the URL
terraform output static_web_app_hostname
```

Open `https://<that-hostname>` in your browser.

If you left the Azure AD auth enabled in `staticwebapp.config.json`, you'll be redirected to sign in with your Microsoft account first. To **disable auth** for an internal tool (e.g. on a private network), remove the `routes` and `auth` blocks from `frontend/staticwebapp.config.json` and redeploy.

---

## Verification checklist

- [ ] `terraform apply` completed with no errors
- [ ] PAT stored in Key Vault (`az keyvault secret show ...`)
- [ ] All 4 functions visible in Azure portal / CLI
- [ ] RefreshCache ran successfully (check logs)
- [ ] `GET https://<FUNC_APP_NAME>.azurewebsites.net/api/repos` returns JSON
- [ ] Frontend loads at the SWA hostname
- [ ] Branches tab shows data
- [ ] PRs tab shows data
- [ ] Filters and sorting work

---

## Troubleshooting

### "KeyVault reference not resolved" in Function App logs
The Managed Identity hasn't been granted Key Vault access yet. Terraform handles this, but there can be a propagation delay. Wait 2–3 minutes and restart the Function App:
```bash
az functionapp restart --name <FUNC_APP_NAME> --resource-group <RESOURCE_GROUP_NAME>
```

### "Rate limit exceeded" in RefreshCache logs
Your PAT is hitting GitHub Enterprise API rate limits (5,000 req/hr for authenticated requests). The client auto-sleeps and retries. If you have 15+ repos with many branches, the first run may take several minutes.

### Frontend shows "Error loading branches"
The Function App URL might not match. Open browser DevTools → Network tab, check what URL `/api/branches` resolves to. The SWA routes `/api/*` to the Function App automatically only when they're linked — confirm by checking the SWA's "Linked backends" in Azure portal.

### Terraform error: "Storage account name already taken"
Storage account names are globally unique. Re-run `terraform apply` — the `random_string` suffix will generate a new name.

---

## Updating the PAT when it expires

```bash
az keyvault secret set \
  --vault-name <KV_NAME> \
  --name "github-pat" \
  --value "<NEW_PAT>"

az functionapp restart --name <FUNC_APP_NAME> --resource-group <RESOURCE_GROUP_NAME>
```

---

## Teardown (remove everything)

```bash
cd terraform
terraform destroy \
  -var="github_enterprise_hostname=<YOUR_GHE_HOSTNAME>" \
  -var="github_org=<YOUR_ORG_NAME>"
```
