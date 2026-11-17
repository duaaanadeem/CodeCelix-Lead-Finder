
from datetime import datetime, timezone
from decimal import Decimal
from uuid import uuid4
from unittest.mock import AsyncMock

import pytest
from pydantic import ValidationError

from app.modules.results.schemas import (
    LeadFeedbackRequest,
    LeadFeedbackResponse,
    LeadListResponse,
    LeadResponse,
)
from app.modules.results import repository, service


def make_lead():
    return {
        "id": uuid4(),
        "business_name": "Test Business",
        "niche": "Restaurant",
        "country": "EG",
        "city": "Cairo",
        "website": {
            "url": "https://example.com",
            "has_website": True,
        },
        "whatsapp": {
            "number": "+201001234567",
            "status": "CONFIRMED",
            "type": "MANUAL",
            "type_confidence": Decimal("0.95"),
            "source_url": "https://example.com/contact",
        },
        "chatbot": {
            "value": "NO",
            "vendor": None,
            "kind": None,
        },
        "hot_lead": True,
        "phone": "+201001234567",
        "email": None,
        "address": "Cairo",
        "confidence": Decimal("0.95"),
        "evidence_url": "https://example.com/evidence",
        "checked_at": datetime.now(timezone.utc),
        "exported_at": None,
    }


def test_lead_response_valid_data():
    lead = LeadResponse(**make_lead())

    assert lead.business_name == "Test Business"
    assert lead.whatsapp.number == "+201001234567"
    assert lead.website.has_website is True
    assert lead.chatbot.value == "NO"
    assert lead.hot_lead is True
    assert lead.confidence == Decimal("0.95")


def test_lead_response_rejects_invalid_wa_status():
    data = make_lead()
    data["whatsapp"]["status"] = "INVALID"

    with pytest.raises(ValidationError):
        LeadResponse(**data)


def test_lead_response_rejects_invalid_wa_type():
    data = make_lead()
    data["whatsapp"]["type"] = "INVALID"

    with pytest.raises(ValidationError):
        LeadResponse(**data)


def test_lead_list_response():
    lead = LeadResponse(**make_lead())

    response = LeadListResponse(
        items=[lead],
        total=1,
        limit=20,
        offset=0,
    )

    assert len(response.items) == 1
    assert response.items[0].business_name == "Test Business"
    assert response.total == 1


def test_lead_feedback_request_valid():
    request = LeadFeedbackRequest(
        type="CORRECT",
        note="Valid WhatsApp number",
    )

    assert request.type == "CORRECT"


def test_lead_feedback_request_rejects_invalid_type():
    with pytest.raises(ValidationError):
        LeadFeedbackRequest(type="INVALID")


def test_lead_feedback_request_note_max_length():
    with pytest.raises(ValidationError):
        LeadFeedbackRequest(
            type="CORRECT",
            note="x" * 2001,
        )


def test_lead_feedback_response():
    response = LeadFeedbackResponse(
        id=uuid4(),
        lead_id=uuid4(),
        user_id=uuid4(),
        type="WRONG_WHATSAPP",
        note="Wrong number",
        created_at=datetime.now(timezone.utc),
    )

    assert response.type == "WRONG_WHATSAPP"


@pytest.mark.asyncio
async def test_get_job_for_user():
    conn = AsyncMock()
    expected = {"id": uuid4()}
    conn.fetchrow.return_value = expected

    result = await repository.get_job_for_user(
        conn, expected["id"], uuid4()
    )

    assert result == expected
    conn.fetchrow.assert_awaited_once()


@pytest.mark.asyncio
async def test_list_job_leads_returns_rows_and_total():
    conn = AsyncMock()
    rows = [{"id": uuid4(), "business_name": "Business"}]

    conn.fetch.return_value = rows
    conn.fetchval.return_value = 1

    result_rows, total = await repository.list_job_leads(
        conn,
        uuid4(),
        limit=20,
        offset=0,
    )

    assert result_rows == rows
    assert total == 1


@pytest.mark.asyncio
async def test_list_job_leads_rejects_invalid_sort():
    conn = AsyncMock()

    with pytest.raises(ValueError):
        await repository.list_job_leads(
            conn,
            uuid4(),
            sort="invalid_column",
        )

    conn.fetch.assert_not_awaited()


@pytest.mark.asyncio
async def test_get_lead_for_user():
    conn = AsyncMock()
    conn.fetchrow.return_value = {"id": uuid4()}

    result = await repository.get_lead_for_user(
        conn, uuid4(), uuid4()
    )

    assert result is not None


@pytest.mark.asyncio
async def test_create_feedback():
    conn = AsyncMock()
    expected = {
        "id": uuid4(),
        "type": "CORRECT",
    }
    conn.fetchrow.return_value = expected

    result = await repository.create_feedback(
        conn,
        uuid4(),
        uuid4(),
        "CORRECT",
        "Looks good",
    )

    assert result == expected


@pytest.mark.asyncio
async def test_list_leads_job_not_found():
    conn = AsyncMock()
    conn.fetchrow.return_value = None

    with pytest.raises(LookupError, match="Search job not found"):
        await service.list_leads(
            conn,
            job_id=uuid4(),
            user_id=uuid4(),
        )


@pytest.mark.asyncio
async def test_submit_feedback_lead_not_found():
    conn = AsyncMock()
    conn.fetchrow.return_value = None

    request = LeadFeedbackRequest(type="CORRECT")

    with pytest.raises(LookupError, match="Lead not found"):
        await service.submit_feedback(
            conn,
            lead_id=uuid4(),
            user_id=uuid4(),
            request=request,
        )


@pytest.mark.asyncio
async def test_submit_feedback_duplicate():
    import asyncpg

    conn = AsyncMock()
    conn.fetchrow.side_effect = [
        {"id": uuid4()},
        asyncpg.UniqueViolationError("duplicate feedback"),
    ]

    request = LeadFeedbackRequest(type="CORRECT")

    with pytest.raises(
        ValueError,
        match="You already submitted this feedback",
    ):
        await service.submit_feedback(
            conn,
            lead_id=uuid4(),
            user_id=uuid4(),
            request=request,
        )
