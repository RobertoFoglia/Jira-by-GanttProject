import pytest
from pydantic import ValidationError

from jira_gantt.models.stream import Perimeter, StreamDefinition
from jira_gantt.services.streams import StreamError, slugify
from tests.conftest import NOW


def test_perimeter_normalizes_ticket_keys() -> None:
    perimeter = Perimeter(ticket=[" fd-1", "FD-2", "fd-1", ""])
    assert perimeter.tickets == ["FD-1", "FD-2"]
    assert perimeter.describe() == "Ticket: FD-1, FD-2"


@pytest.mark.parametrize(
    "data",
    [{}, {"ticket": ["FD-1"], "jql": "project = FD"}, {"jql": "   "}],
)
def test_perimeter_requires_exactly_one_source(data: dict[str, object]) -> None:
    with pytest.raises(ValidationError, match="una sola delle due"):
        Perimeter.model_validate(data)


def test_perimeter_rejects_invalid_keys() -> None:
    with pytest.raises(ValidationError, match="chiavi Jira non valide: FIRMA"):
        Perimeter(ticket=["FIRMA"])


@pytest.mark.parametrize(
    ("name", "slug"),
    [
        ("Firma digitale", "firma-digitale"),
        ("Firma digitale – fase 2", "firma-digitale-fase-2"),
        ("Città & Comuni", "citta-comuni"),
    ],
)
def test_slugify(name: str, slug: str) -> None:
    assert slugify(name) == slug


def test_slugify_without_letters_fails() -> None:
    with pytest.raises(StreamError):
        slugify("– !")


def test_stream_definition_validates_slug() -> None:
    with pytest.raises(ValidationError, match="slug non valido"):
        StreamDefinition(slug="Firma Digitale", nome="X", perimetro=Perimeter(jql="a"), creato_il=NOW)
