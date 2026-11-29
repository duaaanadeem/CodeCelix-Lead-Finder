"""Public contracts for the website inspection pipeline."""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, model_validator


WhatsAppType = Literal["MANUAL", "AUTOMATED", "UNKNOWN"]
WhatsAppStatus = Literal["CONFIRMED", "PROBABLE"]
ChatbotValue = Literal["YES", "NO", "UNKNOWN"]


class InspectionRequest(BaseModel):
    """Business data accepted from discovery or an inspection queue."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    business_id: str
    job_id: str
    name: str
    website_url: HttpUrl | None = None
    phone_e164: str | None = None
    country: str | None = None
    city: str | None = None
    niche: str | None = None
    source: str
    discovered_links: list[HttpUrl] = Field(default_factory=list)

    @property
    def business_name(self) -> str:
        return self.name


class DetectedSignals(BaseModel):
    """Evidence collected while inspecting a website."""

    model_config = ConfigDict(extra="allow")

    website: dict[str, Any] = Field(default_factory=dict)
    whatsapp: dict[str, Any] = Field(default_factory=dict)
    chatbot: dict[str, Any] = Field(default_factory=dict)


class VendorMatch(BaseModel):
    vendor: str
    kind: Literal["AI_BOT", "LIVE_CHAT", "UNKNOWN_WIDGET"] | None = None
    is_website_chatbot: bool = False
    is_whatsapp_automation: bool = False
    matched_signatures: list[str] = Field(default_factory=list)


class InspectionResult(BaseModel):
    """Immutable inspection result shape persisted by the repository."""

    model_config = ConfigDict(extra="forbid")

    business_id: str
    inspector_version: str
    tier: Literal[1, 2] | None = None
    status: Literal["OK", "BLOCKED", "TIMEOUT", "NO_WEBSITE", "ERROR"]
    status_detail: str | None = None
    has_website: bool
    final_url: str | None = None
    http_status: int | None = None
    pages_checked: int = Field(default=0, ge=0, le=5)
    wa_number_e164: str | None = None
    wa_status: WhatsAppStatus | None = None
    wa_rule: int | None = Field(default=None, ge=1, le=4)
    wa_type: WhatsAppType = "UNKNOWN"
    wa_type_confidence: float | None = Field(default=None, ge=0, le=1)
    wa_source_url: str | None = None
    wa_automation_vendor: str | None = None
    chatbot_value: ChatbotValue = "UNKNOWN"
    chatbot_vendor: str | None = None
    chatbot_kind: Literal["AI_BOT", "LIVE_CHAT", "UNKNOWN_WIDGET"] | None = None
    phone_public: str | None = None
    email_public: str | None = None
    confidence: float | None = Field(default=None, ge=0, le=1)
    signals: DetectedSignals = Field(default_factory=DetectedSignals)
    evidence_uri: str | None = None
    html_snapshot_uri: str | None = None
    duration_ms: int | None = None

    @model_validator(mode="after")
    def validate_persistence_invariants(self) -> "InspectionResult":
        if (self.wa_number_e164 is not None) != (self.wa_status is not None):
            raise ValueError("WhatsApp number and status must be provided together")
        if self.wa_status == "PROBABLE" and self.wa_type != "UNKNOWN":
            raise ValueError("probable WhatsApp numbers must have UNKNOWN type")
        if self.wa_number_e164 is None and self.wa_type != "UNKNOWN":
            raise ValueError("WhatsApp type must be UNKNOWN when no number is found")
        if self.wa_type == "MANUAL" and self.status != "OK":
            raise ValueError("MANUAL WhatsApp type requires an OK inspection")
        if (self.status == "NO_WEBSITE") != (not self.has_website):
            raise ValueError("NO_WEBSITE status must match has_website")
        if self.chatbot_value == "NO" and self.status != "OK":
            raise ValueError("NO chatbot result requires an OK inspection")
        if self.chatbot_value == "YES" and self.chatbot_kind is None:
            raise ValueError("YES chatbot result requires a chatbot kind")
        if self.chatbot_value != "YES" and (
            self.chatbot_vendor is not None or self.chatbot_kind is not None
        ):
            raise ValueError("chatbot details require a YES result")
        return self
