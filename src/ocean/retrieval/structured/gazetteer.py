"""Gazetteer: resolve o nome de um lugar (texto livre) em coordenadas.

O LLM nunca informa latitude e longitude: ele passa o NOME e o servidor resolve aqui.
A tabela (`ocean/data/gazetteer.csv`) cobre os 9 estados do Nordeste e os municípios litorâneos
mais consultados das demais UFs costeiras, mais os portos das estações de maré. As coordenadas
dos municípios são as da sede segundo a base do IBGE (conferidas contra ela) e as dos portos vêm
das estações; servem a consultas de previsão de baixa resolução, não a posição precisa.
"""

import csv
import re
import unicodedata
from difflib import SequenceMatcher
from functools import lru_cache
from importlib import resources

from ocean.domain.models.places import Place

# Nomes por extenso de todas as UFs, para "Recife, Pernambuco". "Pará" fica de fora de propósito:
# normalizado vira "para", palavra comum ("maré para amanhã") que seria lida como estado.
_STATE_NAMES = {
    "acre": "AC", "alagoas": "AL", "amapa": "AP", "amazonas": "AM", "bahia": "BA",
    "ceara": "CE", "distrito federal": "DF", "espirito santo": "ES", "goias": "GO",
    "maranhao": "MA", "mato grosso do sul": "MS", "mato grosso": "MT", "minas gerais": "MG",
    "paraiba": "PB", "parana": "PR", "pernambuco": "PE", "piaui": "PI",
    "rio de janeiro": "RJ", "rio grande do norte": "RN", "rio grande do sul": "RS",
    "rondonia": "RO", "roraima": "RR", "santa catarina": "SC", "sao paulo": "SP",
    "sergipe": "SE", "tocantins": "TO",
}  # fmt: skip
SUGGESTION_LIMIT = 5
SUGGESTION_MIN_SCORE = 0.75


def normalize(text: str) -> str:
    """Minúsculas, sem acentos e sem pontuação: 'São Luís, MA' -> 'sao luis ma'."""
    decomposed = unicodedata.normalize("NFKD", text)
    ascii_text = "".join(c for c in decomposed if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", ascii_text.lower()).strip()


@lru_cache(maxsize=1)
def _load() -> tuple[tuple[Place, ...], dict[str, tuple[Place, ...]]]:
    """Lugares e índice por nome/apelido normalizado. Um nome pode apontar para mais de um
    lugar (homônimos em UFs diferentes): `resolve` trata isso como ambíguo, não como erro."""
    path = resources.files("ocean").joinpath("data/gazetteer.csv")
    places: list[Place] = []
    index: dict[str, list[Place]] = {}
    with path.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            place = Place(
                name=row["name"],
                uf=row["uf"],
                kind=row["kind"],
                latitude=float(row["latitude"]),
                longitude=float(row["longitude"]),
            )
            places.append(place)
            names = [row["name"], *filter(None, row["aliases"].split("|"))]
            for name in names:
                index.setdefault(normalize(name), []).append(place)
    return tuple(places), {key: tuple(value) for key, value in index.items()}


def all_places() -> list[Place]:
    return list(_load()[0])


def _strip_state(query: str) -> tuple[str, str | None]:
    """Separa um estado no fim da consulta ('recife pe', 'recife pernambuco')."""
    for state_name, uf in _STATE_NAMES.items():
        if query.endswith(" " + state_name):
            return query[: -len(state_name)].strip(), uf
    parts = query.rsplit(" ", 1)
    if len(parts) == 2 and len(parts[1]) == 2:
        return parts[0], parts[1].upper()
    return query, None


def _unique(places: "list[Place] | tuple[Place, ...]") -> Place | None:
    distinct = {place.label: place for place in places}
    return next(iter(distinct.values())) if len(distinct) == 1 else None


def resolve(text: str) -> Place | None:
    """Devolve o lugar citado em `text`, ou None se não houver correspondência única.

    Aceita 'Recife', 'Recife, PE', 'maré em Santos amanhã' (procura o nome como expressão
    inteira dentro do texto, preferindo o nome mais longo). Um nome que existe em mais de uma
    UF só resolve quando a UF vem junto ('Conde, PB').
    """
    places, index = _load()
    query = normalize(text)
    if not query:
        return None
    if query in index:
        return _unique(index[query])

    stripped, uf = _strip_state(query)
    if uf not in {p.uf for p in places}:
        uf = None  # a última palavra não era um estado conhecido
    else:
        query = stripped
    if stripped in index and uf is not None:
        return _unique([p for p in index[stripped] if p.uf == uf])

    padded = f" {query} "
    found = {key: value for key, value in index.items() if f" {key} " in padded}
    if uf is not None:
        found = {key: [p for p in value if p.uf == uf] for key, value in found.items()}
        found = {key: value for key, value in found.items() if value}
    if not found:
        return None
    longest = max(len(key) for key in found)
    return _unique([p for key, value in found.items() if len(key) == longest for p in value])


def suggest(text: str, limit: int = SUGGESTION_LIMIT) -> list[Place]:
    """Até `limit` lugares com nome parecido com `text`, do mais ao menos parecido.

    Serve a erros de digitação ('Fortalesa') e a homônimos ('Conde' existe em mais de uma
    UF). Compara cada nome com janelas de mesmo tamanho da consulta, então 'maré em Fortalesa
    amanhã' também acha Fortaleza. Sem nada parecido devolve [] em vez de despejar a tabela.
    """
    _, index = _load()
    tokens = normalize(text).split()
    if not tokens:
        return []
    scored: dict[str, tuple[float, Place]] = {}
    for key, places in index.items():
        size = len(key.split())
        windows = [" ".join(tokens[i : i + size]) for i in range(max(1, len(tokens) - size + 1))]
        score = max(SequenceMatcher(None, window, key).ratio() for window in windows)
        if score < SUGGESTION_MIN_SCORE:
            continue
        for place in places:
            if place.label not in scored or score > scored[place.label][0]:
                scored[place.label] = (score, place)
    ranked = sorted(scored.values(), key=lambda item: (-item[0], item[1].label))
    return [place for _, place in ranked[:limit]]


def unknown_place_data(text: str) -> dict:
    """Corpo `data` das ferramentas quando o lugar não foi reconhecido."""
    return {"requested_place": text, "suggestions": [p.label for p in suggest(text)]}
