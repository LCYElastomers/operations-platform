"""LCY-convention email generation and notification eligibility."""

from __future__ import annotations

from app.documents.email_generation import (
    notification_email_eligible,
    propose_lcy_email,
)


def test_standard_name() -> None:
    result = propose_lcy_email(first_name="Steven", last_name="Ripkowski")
    assert result.status == "ok"
    assert result.email == "steven.ripkowski@lcygroup.com"


def test_compound_surname_hyphen_preserved() -> None:
    result = propose_lcy_email(first_name="Anne-Marie", last_name="Van-Dyke")
    assert result.status == "ok"
    assert result.email == "anne-marie.van-dyke@lcygroup.com"


def test_compound_surname_spaces_collapsed() -> None:
    result = propose_lcy_email(first_name="Mary", last_name="Van Dyke")
    assert result.status == "ok"
    assert result.email == "mary.vandyke@lcygroup.com"


def test_middle_initial_flagged_not_guessed() -> None:
    result = propose_lcy_email(first_name="Marianne W.", last_name="Anderson")
    assert result.status == "ambiguous"
    assert result.email is None
    assert result.reason is not None


def test_apostrophe_removed() -> None:
    result = propose_lcy_email(first_name="Patrick", last_name="O'Brien")
    assert result.status == "ok"
    assert result.email == "patrick.obrien@lcygroup.com"


def test_missing_names() -> None:
    assert propose_lcy_email(first_name=None, last_name="Smith").status == "missing_name"
    assert propose_lcy_email(first_name="Ada", last_name="").status == "missing_name"


def test_suffix_flagged() -> None:
    result = propose_lcy_email(first_name="John", last_name="Smith Jr.")
    assert result.status == "ambiguous"


def test_whitespace_and_case_normalized() -> None:
    result = propose_lcy_email(first_name="  ADA ", last_name=" LOVELACE ")
    assert result.status == "ok"
    assert result.email == "ada.lovelace@lcygroup.com"


def test_notification_eligibility_generated_requires_verification() -> None:
    assert (
        notification_email_eligible(
            email="ada.lovelace@lcygroup.com",
            email_origin="generated",
            email_verified=False,
        )
        is False
    )
    assert (
        notification_email_eligible(
            email="ada.lovelace@lcygroup.com",
            email_origin="generated",
            email_verified=True,
        )
        is True
    )
    assert (
        notification_email_eligible(
            email="ada@example.com",
            email_origin="manual",
            email_verified=False,
        )
        is True
    )
    assert (
        notification_email_eligible(
            email="ada@example.com",
            email_origin="operatorhub",
            email_verified=False,
        )
        is True
    )
    assert (
        notification_email_eligible(email=None, email_origin=None, email_verified=False)
        is False
    )
