# StudyBoard — Coklu Bulut Ders Calisma Planlayici (Azure + AWS)

**Demo Video:** https://youtu.be/PLKHS9r3W_U

Kullanicilarin Microsoft Entra ID ile giris yapip ders gorevi olusturabildigi, Private S3 uzerine ders notu/PDF yukleyebildigi ve AWS Lambda tarafindan otomatik islenerek gorev durumunun `Bekliyor` -> `Hazir` olarak guncellendigi sunucusuz, ~0 USD hedefli coklu bulut web uygulamasi.

---

## Mimari Diyagram

```mermaid
flowchart LR
    U[Kullanici Tarayicisi] -->|MSAL OIDC Giris| EID[Microsoft Entra ID]
    U -->|HTTPS| SWA[Azure Static Web Apps Free<br/>React + Vite + GA4]
    U -->|Bearer JWT| ACA[Azure Container Apps<br/>FastAPI, min_replicas=0]
    ACA -->|Managed Identity RBAC| KV[Azure Key Vault<br/>En Az Yetkili AWS Anahtarlari]
    ACA -->|CRUD| DDB[(AWS DynamoDB<br/>studyboard-items)]
    ACA -->|Presigned PUT/GET URL| S3[(AWS Private S3<br/>eu-north-1)]
    U -->|Dogrudan Presigned PUT/GET| S3
    S3 -->|ObjectCreated Trigger| LAM[AWS Lambda Python 3.13<br/>Boyut/Tur Oku -> Hazir]
    LAM -->|UpdateItem| DDB
    U -->|create_study_item Event| GA4[Google Analytics 4]
```

## Hangi Bilesen Neden O Bulutta?

| Bilesen | Bulut / Servis | Neden Bu Tercih? |
|---|---|---|
| Frontend (React + Vite) | **Azure Static Web Apps (Free, `eastus2`)** | Global CDN, otomatik HTTPS ve ucretsiz katman (`westeurope` yeni abonelik kapasite kisiti nedeniyle `eastus2`). |
| Backend API (Python FastAPI) | **Azure Container Apps (Consumption, `swedencentral`, `min_replicas = 0`)** | Bosta sifira olceklenir (~0 USD), AWS `eu-north-1` (Stockholm) ile ayni sehirde dusuk gecikme, dogrudan `ghcr.io` imaji calistirir. |
| Kimlik Dogrulama | **Microsoft Entra ID** | Standart OIDC/MSAL SPA akisi ve RS256 JWT dogrulama. |
| Gizli Bilgi Yonetimi | **Azure Key Vault (RBAC)** | Backend'in en az yetkili AWS anahtarlarini koddan/env'den izole saklar; Container App User-Assigned Managed Identity ile okur. |
| Dosya Depolama | **AWS S3 (`eu-north-1`, Private)** | Public Access Block + TLS zorunlu + Presigned URL ile dogrudan tarayicidan guvenli yukleme/indirme. |
| Olay Gudumlu Isleme | **AWS Lambda (Python 3.13)** | S3 `ObjectCreated` ile sifir sunucu yonetimi; yuklenen dosyanin boyut ve tur bilgisini okuyup DynamoDB'yi gunceller. |
| Veritabani | **AWS DynamoDB (PAY_PER_REQUEST)** | Always Free kapsaminda, dusuk trafikte ~0 USD, yuksek erisilebilirlik. |
| Container Registry | **GitHub Container Registry (`ghcr.io`)** | Ucretli Azure Container Registry yerine public repo ile 0 USD ve PAT gerektirmez. |
| Analitik | **Google Analytics 4** | Sayfa goruntuleme ve `create_study_item` ozel eventi takibi. |

---

## Proje Yapisi

```text
studyboard/
├── frontend/               # React + Vite + TypeScript + MSAL + GA4
├── backend/                # Python FastAPI + Dockerfile + pytest
├── lambda/                 # AWS Lambda S3 ObjectCreated handler + pytest
├── infra/
│   ├── aws/                # Terraform: Private S3, DynamoDB, Lambda, IAM
│   └── azure/              # Terraform: RG, Key Vault, Container App, SWA, Entra ID
└── .github/workflows/
    ├── pr-check.yml        # PR: lint, pytest, frontend build, terraform fmt/validate/plan
    └── deploy.yml          # main: ghcr.io push -> terraform apply -> SWA deploy
```

---

## Tek Seferlik Manuel Bootstrap Kaynaklari ve Gerekcesi

Terraform ve GitHub Actions'in statik bulut sifresi olmadan (OIDC) ve uzak state ile calisabilmesi icin asagidaki bootstrap kaynaklari tek seferlik CLI ile olusturulmustur:

1. **Terraform Remote State S3 Bucket (`studyboard-tfstate-258506449836`, `eu-north-1`):**
   - *Gerekce:* Terraform kendi backend state bucket'ini olusturamaz (chicken-and-egg). Native S3 locking (`use_lockfile = true`) kullanildigi icin ek DynamoDB lock tablosuna gerek yoktur.
2. **AWS IAM OIDC Provider & Role (`studyboard-github-actions-role`):**
   - *Gerekce:* GitHub Actions'in AWS'e statik erisim anahtari olmadan erismesi icin gereklidir. Trust policy yalnizca `repo:halilemreunal1/studyboard` (`main` ve `pull_request`), izinler yalnizca `studyboard-*` kaynaklari ve `iam:PassRole` yalnizca `lambda.amazonaws.com` ile sinirlandirilmistir.
3. **Azure Entra ID OIDC App / Service Principal (`studyboard-github-actions`):**
   - *Gerekce:* GitHub Actions'in Azure'a OIDC Federated Credentials (`main` ve `pull_request`) ile sifresiz baglanmasi icin gereklidir. `Contributor`, `Role Based Access Control Administrator` ve Graph `Application.ReadWrite.OwnedBy` yetkileriyle sinirlandirilmistir.
4. **Butce Alarmlari:**
   - AWS `My Zero-Spend Budget` ($1/ay) ve Azure `studyboard-budget-5usd` ($5/ay, %80 ve %100 e-posta bildirimi).

---

## CI/CD Akisi (OIDC — Statik Bulut Sifresi Yok)

- **Pull Request (`pr-check.yml`):**
  1. `ruff check`, `pytest` (backend + lambda), `tsc --noEmit && vite build`.
  2. `terraform fmt -check`, `terraform validate`, `terraform plan` (`infra/aws` ve `infra/azure`).
- **Main Merge (`deploy.yml`):**
  1. `backend/Dockerfile` imajini `ghcr.io/halilemreunal1/studyboard/backend:<sha>` olarak build & push eder.
  2. `infra/aws` icin `terraform apply` calistirir.
  3. AWS ciktilarini maskeleyerek `infra/azure` icin `terraform apply` calistirir (AWS anahtarlari Azure Key Vault'a yazilir).
  4. Azure ciktilariyla (`backend_url`, `entra_client_id`, `GA4`) frontend'i derleyip Azure Static Web Apps'e deploy eder.

---

## Tahmini Aylik Maliyet (~0 USD)

| Servis | Plan / Kullanim | Tahmini Aylik Maliyet |
|---|---|---|
| Azure Static Web Apps | Free Tier | $0.00 |
| Azure Container Apps | Consumption (`min_replicas = 0`, 180k vCPU-s ucretsiz) | $0.00 |
| Azure Key Vault | Standard (ilk 10k islem $0.03, demo kullaniminda ~$0) | ~$0.00 |
| Azure Log Analytics | PerGB2018 (5 GB/ay ucretsiz, `daily_quota_gb = 0.1`) | $0.00 |
| Microsoft Entra ID | Free Tier | $0.00 |
| AWS S3 (`eu-north-1`) | Free Tier / birkac MB | ~$0.00 |
| AWS DynamoDB | On-Demand (Always Free 25 GB / 200M istek) | $0.00 |
| AWS Lambda | Always Free (1M istek / 400k GB-s) | $0.00 |
| GitHub Container Registry (`ghcr.io`) | Public paket | $0.00 |
| Google Analytics 4 | Standart | $0.00 |

---

## Izleme, Loglama ve Guvenlik Notlari

- **Giris Loglari:** Azure Portal -> Microsoft Entra ID -> Sign-in logs (7 gun, Free tier).
- **Backend API Loglari:** Azure Container Apps (`ca-studyboard-api`) -> Log stream / Log Analytics (`law-studyboard`, 30 gun, `0.1 GB/gun` kota).
- **Dosya Isleme Loglari:** AWS CloudWatch Logs (`/aws/lambda/studyboard-file-processor`, 7 gun) — yalnizca metadata (`user_id`, `item_id`, `size`, `content_type`), dosya icerigi loglanmaz.
- **Analitik:** Google Analytics 4 (`G-6CL783VPE6`) -> Realtime & Events (`create_study_item`, PII icermez).
- **Veri Izolasyonu:** S3 tamamen Private (Public Access Block + TLS zorunlu + 5 dk presigned URL); DynamoDB kayitlari kullanici `user_id` (`oid`/`sub`) ile izoledir.

### Gelecek Iyilestirmeler (Uretim Ortami Icin)
- **Yonetici Erisim Sinirlandirmasi:** SSE-S3 yerine AWS KMS CMK + IAM explicit `Deny` veya tarayici tarafi **Client-Side Encryption** ile bulut yoneticisinin dahi dosya icerigini okuyamamasi.
- **Uygulama Ici Audit Log & CloudTrail Data Events:** Kim/ne zaman yukledi-sildi kayitlarinin yapilandirilmis JSON audit log olarak tutulmasi.
- **WAF / Rate Limiting:** Azure Front Door veya API katmaninda istek hizi sinirlandirmasi.

---

## Tam Temizlik (Demo Sonrasi)

```powershell
# 1. Terraform ile yonetilen Azure ve AWS kaynaklarini sil
terraform -chdir=infra/azure destroy -auto-approve
terraform -chdir=infra/aws destroy -auto-approve

# 2. Tek seferlik bootstrap kaynaklarini elle sil
# - AWS S3 state bucket (tum versiyonlari bosaltip sil): studyboard-tfstate-258506449836
# - AWS IAM role & OIDC provider: studyboard-github-actions-role
# - Azure Entra ID App: studyboard-github-actions
```
