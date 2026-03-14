"""
AI Incident Response - Proof of Concept

Receives webhooks from GCP Cloud Monitoring, analyzes alerts via LLM (OpenAI-style),
and suggests recovery commands (e.g. kubectl) for SREs.

This module provides a FastAPI application with webhook endpoint, prompt construction,
and a mock LLM client for demonstration purposes.
"""

import json
import logging
from typing import Any, Optional

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

# -----------------------------------------------------------------------------
# Logging configuration
# -----------------------------------------------------------------------------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%dT%H:%M:%SZ",
)
logger = logging.getLogger(__name__)

app = FastAPI(
    title="AI Incident Response PoC",
    description="Webhook receiver for Cloud Monitoring alerts with LLM-based recovery suggestions.",
    version="0.1.0",
)


# -----------------------------------------------------------------------------
# Request / Response models (Cloud Monitoring–compatible + extensible)
# -----------------------------------------------------------------------------


class AlertResource(BaseModel):
    """Resource (e.g. GCE instance, GKE pod) that triggered the alert."""

    type: Optional[str] = Field(None, description="Resource type (e.g. gce_instance, k8s_container).")
    labels: Optional[dict[str, str]] = Field(default_factory=dict, description="Resource labels.")


class AlertMetric(BaseModel):
    """Metric that violated the policy condition."""

    type: Optional[str] = Field(None, description="Metric type (e.g. compute.googleapis.com/instance/cpu/utilization).")
    labels: Optional[dict[str, str]] = Field(default_factory=dict, description="Metric labels.")


class AlertPolicy(BaseModel):
    """Alerting policy that generated this incident."""

    name: Optional[str] = None
    display_name: Optional[str] = None


class WebhookAlertPayload(BaseModel):
    """
    Incoming webhook payload from Cloud Monitoring (or compatible sources).

    Supports both the documented incident structure and a minimal custom payload
    for testing. All fields are optional to tolerate varying webhook formats.
    """

    incident_id: Optional[str] = Field(None, alias="incident_id")
    resource_id: Optional[str] = Field(None, alias="resource_id")
    resource_name: Optional[str] = Field(None, alias="resource_name")
    resource: Optional[AlertResource] = None
    metric: Optional[AlertMetric] = None
    policy_name: Optional[str] = Field(None, alias="policy_name")
    policy_user_labels: Optional[dict[str, str]] = Field(None, alias="policy_user_labels")
    policy: Optional[AlertPolicy] = None
    condition_name: Optional[str] = Field(None, alias="condition_name")
    condition: Optional[dict[str, Any]] = None
    state: Optional[str] = Field(None, description="OPEN or CLOSED")
    started_at: Optional[int] = Field(None, alias="started_at")
    ended_at: Optional[int] = Field(None, alias="ended_at")
    url: Optional[str] = None
    summary: Optional[str] = None
    documentation: Optional[dict[str, Any]] = None

    class Config:
        populate_by_name = True
        extra = "ignore"


class RecoveryCommand(BaseModel):
    """A single suggested recovery command with description."""

    description: str = Field(..., description="Short explanation of what this command does.")
    command: str = Field(..., description="Shell command (e.g. kubectl, gcloud).")
    risk_level: str = Field("medium", description="low | medium | high")


class IncidentAnalysisResponse(BaseModel):
    """Structured response for SRE: analysis summary and suggested recovery commands."""

    incident_id: Optional[str] = None
    summary: str = Field(..., description="Brief human-readable analysis of the alert.")
    severity_inference: str = Field(..., description="Inferred severity (e.g. low, medium, high, critical).")
    suggested_commands: list[RecoveryCommand] = Field(
        default_factory=list,
        description="Ordered list of suggested recovery commands.",
    )
    raw_llm_response: Optional[str] = Field(None, description="Raw LLM output for debugging (PoC).")


# -----------------------------------------------------------------------------
# Prompt building
# -----------------------------------------------------------------------------


def build_analysis_prompt(payload: WebhookAlertPayload) -> str:
    """
    Build a prompt for the LLM from the webhook payload.

    Extracts policy name, resource, metric, condition, and summary so the model
    can suggest relevant recovery steps (e.g. kubectl, gcloud).

    Args:
        payload: Parsed webhook payload from Cloud Monitoring.

    Returns:
        A single string prompt for the LLM.
    """
    parts = [
        "You are an SRE assistant. Analyze the following GCP Cloud Monitoring alert and suggest recovery commands.",
        "Respond with: 1) A short summary (2-3 sentences). 2) Inferred severity (low/medium/high/critical).",
        "3) A JSON array of suggested commands, each with: description, command, risk_level (low/medium/high).",
        "Use only kubectl, gcloud, or standard shell commands. Be concise.",
        "",
        "--- Alert payload (JSON) ---",
        payload.model_dump_json(exclude_none=True),
        "--- End payload ---",
    ]
    return "\n".join(parts)


# -----------------------------------------------------------------------------
# Mock LLM client (replace with OpenAI/Vertex etc. in production)
# -----------------------------------------------------------------------------


def call_llm_mock(prompt: str) -> str:
    """
    Mock LLM invocation for PoC. Returns a fixed structured response.

    In production, replace with a real client (e.g. openai.ChatCompletion.create
    or Vertex AI generate_content), and parse the model output into
    IncidentAnalysisResponse.

    Args:
        prompt: Full prompt string (built from build_analysis_prompt).

    Returns:
        Simulated LLM response string (structured text/JSON).
    """
    logger.info("Mock LLM called with prompt length=%d", len(prompt))
    # Simulate a realistic response for demo purposes
    return json.dumps({
        "summary": "Alert indicates a potential resource or metric threshold violation. Check the affected resource and metric type in the payload.",
        "severity_inference": "medium",
        "suggested_commands": [
            {
                "description": "List pods in the default namespace to identify unhealthy workloads.",
                "command": "kubectl get pods -A | grep -v Running",
                "risk_level": "low",
            },
            {
                "description": "Describe the affected pod for events and state.",
                "command": "kubectl describe pod <POD_NAME> -n <NAMESPACE>",
                "risk_level": "low",
            },
            {
                "description": "Check node resource usage if the metric suggests node-level issue.",
                "command": "kubectl top nodes",
                "risk_level": "low",
            },
        ],
    })


def parse_llm_response_to_analysis(
    raw: str, incident_id: Optional[str] = None
) -> IncidentAnalysisResponse:
    """
    Parse the mock (or real) LLM response into IncidentAnalysisResponse.

    Handles both JSON object and plain text. For PoC, if parsing fails,
    wraps the raw string in a minimal response.

    Args:
        raw: Raw LLM response string.
        incident_id: Optional incident identifier to attach.

    Returns:
        Structured IncidentAnalysisResponse.
    """
    summary = "Analysis unavailable."
    severity = "medium"
    commands: list[RecoveryCommand] = []

    try:
        data = json.loads(raw)
        if isinstance(data, dict):
            summary = data.get("summary", summary)
            severity = data.get("severity_inference", severity)
            for c in data.get("suggested_commands", []):
                if isinstance(c, dict):
                    commands.append(
                        RecoveryCommand(
                            description=c.get("description", ""),
                            command=c.get("command", ""),
                            risk_level=c.get("risk_level", "medium"),
                        )
                    )
    except json.JSONDecodeError:
        summary = raw[:500] if raw else summary
        logger.warning("LLM response was not valid JSON; using raw text as summary.")

    return IncidentAnalysisResponse(
        incident_id=incident_id,
        summary=summary,
        severity_inference=severity,
        suggested_commands=commands,
        raw_llm_response=raw,
    )


# -----------------------------------------------------------------------------
# API routes
# -----------------------------------------------------------------------------


@app.get("/health", tags=["Health"])
def health() -> dict[str, str]:
    """Liveness/readiness probe for Cloud Run and load balancers."""
    return {"status": "ok", "service": "ai-incident-response-poc"}


@app.post(
    "/webhook/alert",
    response_model=IncidentAnalysisResponse,
    status_code=status.HTTP_200_OK,
    tags=["Webhook"],
)
async def webhook_alert(request: Request) -> IncidentAnalysisResponse:
    """
    Receive a Cloud Monitoring (or compatible) webhook payload, analyze it via LLM,
    and return suggested recovery commands for SREs.

    Expects JSON body. Tolerates extra fields and missing optional fields.
    """
    try:
        body = await request.json()
    except Exception as e:
        logger.exception("Failed to parse webhook body as JSON: %s", e)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid JSON in request body.",
        ) from e

    logger.info("Webhook received: keys=%s", list(body.keys()) if isinstance(body, dict) else "non-dict")

    try:
        payload = WebhookAlertPayload.model_validate(body)
    except Exception as e:
        logger.warning("Webhook validation failed (using partial payload): %s", e)
        payload = WebhookAlertPayload.model_validate({})

    incident_id = payload.incident_id or payload.resource_id or "unknown"
    logger.info("Processing incident_id=%s state=%s", incident_id, payload.state)

    if payload.state == "CLOSED":
        logger.info("Incident CLOSED; returning minimal response.")
        return IncidentAnalysisResponse(
            incident_id=incident_id,
            summary="Incident is closed. No recovery actions suggested.",
            severity_inference="none",
            suggested_commands=[],
        )

    try:
        prompt = build_analysis_prompt(payload)
        raw_response = call_llm_mock(prompt)
        result = parse_llm_response_to_analysis(raw_response, incident_id=incident_id)
        logger.info("Analysis completed for incident_id=%s", incident_id)
        return result
    except Exception as e:
        logger.exception("LLM or parse error for incident_id=%s: %s", incident_id, e)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to analyze alert; check server logs.",
        ) from e


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """Catch-all for unhandled exceptions; log and return 500."""
    logger.exception("Unhandled exception: %s", exc)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={"detail": "An internal error occurred."},
    )


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=8080,
        log_level="info",
    )
