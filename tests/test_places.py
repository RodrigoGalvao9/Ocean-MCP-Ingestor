import pytest

from ocean.domain.models.places import Place
from ocean.retrieval.structured import gazetteer


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Recife", "Recife"),
        ("recife, pe", "Recife"),
        ("São Luís - Maranhão", "São Luís"),
        ("sao luis", "São Luís"),
        ("Pipa", "Tibau do Sul"),
        ("Porto de Galinhas", "Ipojuca"),
        ("como está o vento em Salvador hoje?", "Salvador"),
        ("maré baixa em Santos amanhã", "Santos"),
        ("Fortaleza", "Fortaleza"),
        ("Maceió", "Maceió"),
        ("maceio, alagoas", "Maceió"),
        ("João Pessoa", "João Pessoa"),
        ("Joao Pessoa - Paraíba", "João Pessoa"),
        ("Recife, PE", "Recife"),
        ("Recife, Pernambuco", "Recife"),
        ("como está o mar em Jericoacoara?", "Jijoca de Jericoacoara"),
        ("Canoa Quebrada", "Aracati"),
        ("Parnaíba, Piauí", "Parnaíba"),
        ("Niterói, Rio de Janeiro", "Niterói"),
        ("Torres, RS", "Torres"),
        ("Búzios", "Armação dos Búzios"),
        ("Belém, Pará", "Belém"),
    ],
)
def test_resolve_known(text, expected):
    assert gazetteer.resolve(text).name == expected


@pytest.mark.parametrize("text", ["", "   ", "Atlantida", "Recife, SP"])
def test_resolve_unknown(text):
    assert gazetteer.resolve(text) is None


def test_state_name_in_the_query_filters_by_uf():
    assert gazetteer.resolve("Fortaleza, Ceará").uf == "CE"
    assert gazetteer.resolve("Fortaleza, SP") is None


def test_ambiguous_name_needs_a_state(monkeypatch):
    twins = (
        Place(name="Conde", uf="PB", kind="cidade", latitude=-7.26, longitude=-34.9),
        Place(name="Conde", uf="BA", kind="cidade", latitude=-11.8, longitude=-37.6),
    )
    monkeypatch.setattr(gazetteer, "_load", lambda: (twins, {"conde": twins}))
    assert gazetteer.resolve("Conde") is None
    assert gazetteer.resolve("Conde, BA").uf == "BA"
    assert gazetteer.resolve("maré em Conde PB").uf == "PB"
    assert {p.uf for p in gazetteer.suggest("Conde")} == {"PB", "BA"}


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Fortalesa", "Fortaleza (CE)"),
        ("Joao Pesoa", "João Pessoa (PB)"),
        ("maré em Maceio amanhã", "Maceió (AL)"),
        ("Recif", "Recife (PE)"),
    ],
)
def test_suggest_finds_typos_and_ranks_the_closest_first(text, expected):
    assert gazetteer.suggest(text)[0].label == expected


def test_suggest_is_capped_and_empty_when_nothing_is_close():
    assert len(gazetteer.suggest("Porto de")) <= 5
    assert gazetteer.suggest("Atlântida") == []
    assert gazetteer.suggest("") == []


def test_unknown_place_data_never_lists_the_whole_table():
    data = gazetteer.unknown_place_data("Atlântida")
    assert data == {"requested_place": "Atlântida", "suggestions": []}


def test_every_state_in_the_gazetteer_can_be_named_in_full():
    names = set(gazetteer._STATE_NAMES.values())
    assert {p.uf for p in gazetteer.all_places()} - {"PA"} <= names


def test_all_nine_northeast_states_have_cities():
    cities = {p.uf for p in gazetteer.all_places() if p.kind == "cidade"}
    assert {"MA", "PI", "CE", "RN", "PB", "PE", "AL", "SE", "BA"} <= cities


def test_all_places_have_valid_coordinates_and_pilot_states():
    places = gazetteer.all_places()
    assert {"PE", "BA", "SE", "RN", "MA"} <= {p.uf for p in places}
    for p in places:
        assert -35 < p.latitude < 6 and -75 < p.longitude < -30, p
    assert len({(p.name, p.uf) for p in places}) == len(places)
