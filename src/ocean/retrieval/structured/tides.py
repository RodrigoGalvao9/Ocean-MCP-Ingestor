"""Consultas de marés no Postgres (somente leitura)."""

from datetime import datetime

import psycopg

from ocean.domain.models.tide import TideEvent, TideStation


def stations_with_events(
    conn: psycopg.Connection, start: datetime, end: datetime
) -> list[TideStation]:
    """Estações que têm eventos em [start, end]; só elas podem responder à consulta."""
    rows = conn.execute(
        """
        SELECT s.id, s.name, s.uf, s.latitude, s.longitude, s.chart_number, s.timezone, s.datum_note
        FROM tide_stations s
        WHERE EXISTS (
            SELECT 1 FROM tide_events e
            WHERE e.station_id = s.id AND e.event_at BETWEEN %s AND %s
        )
        """,
        (start, end),
    ).fetchall()
    return [TideStation(**row) for row in rows]


def events_between(
    conn: psycopg.Connection, station_id: str, start: datetime, end: datetime
) -> list[TideEvent]:
    rows = conn.execute(
        """
        SELECT station_id, event_at AS at, kind, height_m::float AS height_m, edition
        FROM tide_events
        WHERE station_id = %s AND event_at BETWEEN %s AND %s
        ORDER BY event_at
        """,
        (station_id, start, end),
    ).fetchall()
    return [TideEvent(**row) for row in rows]


def coverage(
    conn: psycopg.Connection, station_id: str | None = None
) -> tuple[datetime, datetime] | None:
    """First and last tide event of one station, or of the whole table when station_id is None."""
    row = conn.execute(
        """
        SELECT MIN(event_at) AS first_at, MAX(event_at) AS last_at
        FROM tide_events
        WHERE (%s::text IS NULL OR station_id = %s)
        """,
        (station_id, station_id),
    ).fetchone()
    if row is None or row["first_at"] is None:
        return None
    return row["first_at"], row["last_at"]
