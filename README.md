# GCP AI Incident Response – Proof of Concept

A small PoC that receives **GCP Cloud Monitoring** webhooks, analyzes alerts with an LLM (OpenAI-style), and suggests **recovery commands** (e.g. `kubectl`, `gcloud`) for SREs.

## Contents

| File | Description |
|------|-------------|
| `main.py` | FastAPI app: webhook endpoint, prompt building, mock LLM, structured response |
| `main.tf` | Terraform: Cloud Run service, Pub/Sub topic, IAM |
| `Dockerfile` | Container image for Cloud Run |
| `requirements.txt` | Python dependencies |

## Quick start (local)

```bash
pip install -r requirements.txt
uvicorn main:app --reload --port 8080
# POST JSON to http://localhost:8080/webhook/alert (see OpenAPI at /docs)
```

## Deploy to GCP

1. Build and push the image (e.g. Artifact Registry):
   ```bash
   gcloud builds submit --tag REGION-docker.pkg.dev/PROJECT_ID/REPO/ai-incident-response:latest
   ```
2. Apply Terraform:
   ```bash
   terraform init
   terraform apply -var="project_id=YOUR_PROJECT" -var="container_image=REGION-docker.pkg.dev/PROJECT_ID/REPO/ai-incident-response:latest"
   ```
3. Configure Cloud Monitoring alert policy to use a **Webhook** channel with URL:  
   `https://YOUR_CLOUD_RUN_URL/webhook/alert`

## License

MIT (or as you prefer for portfolio use).
