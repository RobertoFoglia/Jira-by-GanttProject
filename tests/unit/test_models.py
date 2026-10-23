import pytest
from pydantic import ValidationError

from jira_gantt.models.stream import Perimeter, StreamDefinition
from jira_gantt.services.streams import StreamError, slugify
from tests.conftest import NOW


def test_perimeter_normalizes_ticket_keys() -> None:
    perimeter = Perimeter(tickets=[" fd-1", "FD-2", "fd-1", ""])
    assert perimeter.tickets == ["FD-1", "FD-2"]
    assert perimeter.describe() == "Tickets: FD-1, FD-2"


@pytest.mark.parametrize(
    "data",
    [{}, {"tickets": ["FD-1"], "jql": "project = FD"}, {"jql": "   "}],
)
def test_perimeter_requires_exactly_one_source(data: dict[str, object]) -> None:
    with pytest.raises(ValidationError, match="exactly one of the two"):
        Perimeter.model_validate(data)


def test_perimeter_rejects_invalid_keys() -> None:
    with pytest.raises(ValidationError, match="invalid Jira keys: SIGNATURE"):
        Perimeter(tickets=["SIGNATURE"])


@pytest.mark.parametrize(
    ("name", "slug"),
    [
        ("Digital signature", "digital-signature"),
        ("Digital signature – phase 2", "digital-signature-phase-2"),
        ("Città & Comuni", "citta-comuni"),  # accents from any language are dropped
    ],
)
def test_slugify(name: str, slug: str) -> None:
    assert slugify(name) == slug


def test_slugify_without_letters_fails() -> None:
    with pytest.raises(StreamError):
        slugify("– !")


def test_stream_definition_validates_slug() -> None:
    with pytest.raises(ValidationError, match="invalid slug"):
        StreamDefinition(slug="Digital Signature", name="X", perimeter=Perimeter(jql="a"), created_at=NOW)
