import socket
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from database import get_connection, get_peer_connection

HOST = "127.0.0.1"
PORT = 5001

MOISTURE_QUESTION = (
    "What is the average moisture inside our kitchen fridges "
    "in the past hours, week and month?"
)

WATER_QUESTION = (
    "What is the average water consumption per cycle across our smart "
    "dishwashers in the past hour, week and month?"
)

ELECTRICITY_QUESTION = (
    "Which house consumed more electricity in the past 24 hours, and by how much?"
)

LITERS_PER_US_GALLON = 3.78541
VOLTAGE = 120.0
SAMPLE_MINUTES = 1


@dataclass(frozen=True)
class Sensor:
    owner: str
    topic: str
    key: str
    factor: float = 1.0


# Refrigerator moisture sensors for both houses
MOISTURE_SENSORS = [
    Sensor(
        "A",
        "ognjenva03@gmail.com/smart-home/fridge1",
        "Fridge1-Moisture"
    ),
    Sensor(
        "A",
        "ognjenva03@gmail.com/smart-home/fridge2",
        "Fridge2-Moisture"
    ),
    Sensor(
        "B",
        "eduardo.mendoza.office@gmail.com/smart-home/refrigerator1",
        "Fridge1_Moisture"
    ),
    Sensor(
        "B",
        "eduardo.mendoza.office@gmail.com/smart-home/refrigerator2",
        "Fridge2_Moisture"
    ),
]


# Dishwasher readings converted into US gallons
WATER_SENSORS = [
    # House A reports liters per sample
    Sensor(
        "A",
        "ognjenva03@gmail.com/smart-home/dishwasher",
        "Dishwasher-WaterUsage",
        1 / LITERS_PER_US_GALLON
    ),

    # House B reports liters per minute
    Sensor(
        "B",
        "eduardo.mendoza.office@gmail.com/smart-home/dishwasher",
        "Dishwasher_WaterFlow",
        SAMPLE_MINUTES / LITERS_PER_US_GALLON
    ),
]


# Electric current sensors for both houses
ELECTRICITY_SENSORS = [
    Sensor(
        "A",
        "ognjenva03@gmail.com/smart-home/fridge1",
        "Fridge1-Ammeter"
    ),
    Sensor(
        "A",
        "ognjenva03@gmail.com/smart-home/fridge2",
        "Fridge2-Ammeter"
    ),
    Sensor(
        "A",
        "ognjenva03@gmail.com/smart-home/dishwasher",
        "Dishwasher-Ammeter"
    ),
    Sensor(
        "B",
        "eduardo.mendoza.office@gmail.com/smart-home/refrigerator1",
        "Fridge1_Ammeter"
    ),
    Sensor(
        "B",
        "eduardo.mendoza.office@gmail.com/smart-home/refrigerator2",
        "Fridge2_Ammeter"
    ),
    Sensor(
        "B",
        "eduardo.mendoza.office@gmail.com/smart-home/dishwasher",
        "Dishwasher_Ammeter"
    ),
]


WINDOWS = [
    ("Past hour", timedelta(hours=1)),
    ("Past week", timedelta(days=7)),
    ("Past month", timedelta(days=30)),
]


# Universal two-way database fallback
def read_merged_samples(sensors, start, as_of):
    """
    Query both databases and recover missing readings.

    Each device reports approximately once per minute.

    We use MQTT topic + timestamp minute as the
    deduplication key.

    When both databases contain the same minute,
    prefer the reading from the device owner's database.

    When the original is missing a minute, use the
    replicated reading from the other database.
    """

    by_topic = {
        sensor.topic: sensor
        for sensor in sensors
    }

    merged = {
        sensor.topic: {}
        for sensor in sensors
    }

    errors = []

    placeholders = ", ".join(
        ["(%s, %s)"] * len(sensors)
    )

    query = f"""
        WITH sensor_map(topic_name, sensor_key) AS (
            VALUES {placeholders}
        )
        SELECT
            v.topic,
            date_trunc('minute', v."time") AS minute_bucket,
            AVG(
                (v.payload ->> m.sensor_key)::numeric
            ) AS reading
        FROM public.sensor_data_virtual AS v
        JOIN sensor_map AS m
            ON v.topic = m.topic_name
        WHERE v."time" >= %s
          AND v."time" <= %s
          AND v.payload::jsonb ? m.sensor_key
        GROUP BY
            v.topic,
            date_trunc('minute', v."time")
    """

    parameters = [
        item
        for sensor in sensors
        for item in (sensor.topic, sensor.key)
    ]

    parameters.extend((start, as_of))

    databases = [
        ("A", get_connection),
        ("B", get_peer_connection),
    ]

    # Query BOTH databases, regardless of which
    # house owns the sensor.
    for database_house, connect in databases:
        try:
            with connect() as conn:
                with conn.cursor() as cursor:
                    cursor.execute(query, parameters)

                    for topic, minute, value in cursor:
                        if value is None:
                            continue

                        sensor = by_topic[topic]

                        current = merged[topic].get(minute)

                        # Prefer the original record when both
                        # databases have the same minute.
                        #
                        # Otherwise, fill missing history
                        # from the database that still has it.
                        if current is None or (
                            database_house == sensor.owner
                            and current[1] != sensor.owner
                        ):
                            merged[topic][minute] = (
                                float(value) * sensor.factor,
                                database_house,
                            )

        except Exception as error:
            errors.append(
                f"House {database_house} database unavailable"
            )

            print(
                f"House {database_house} query error: {error}"
            )

    if len(errors) == 2:
        raise RuntimeError(
            "Neither NeonDB database could be queried"
        )

    return merged, errors


# Select readings inside a requested time window
def window_values(samples, start):
    return [
        (minute, value, source)
        for minute, (value, source) in samples.items()
        if minute >= start
    ]


# Estimate whether historical coverage is sufficient
def near_complete(rows, start, as_of):
    """
    Approximate coverage check for sensors
    reporting once per minute.

    This is a heuristic, not proof that
    every individual event is present.
    """

    if not rows:
        return False

    timestamps = [
        minute
        for minute, value, source in rows
    ]

    expected = (
        as_of - start
    ).total_seconds() / 60

    return (
        len(rows) >= expected * 0.95
        and min(timestamps)
            <= start + timedelta(minutes=5)
        and max(timestamps)
            >= as_of - timedelta(minutes=5)
    )


# Report how many readings came from fallback copies
def source_note(sensors, merged, start):
    recovered = {
        "A": 0,
        "B": 0,
    }

    for sensor in sensors:
        for minute, (value, source) in (
            merged[sensor.topic].items()
        ):
            if minute >= start and source != sensor.owner:
                recovered[sensor.owner] += 1

    if recovered["A"] or recovered["B"]:
        return (
            " | Replica fallback readings: "
            f"House A {recovered['A']}, "
            f"House B {recovered['B']}"
            " (one reading per device/minute;"
            " no duplicate buckets)"
        )

    return (
        " | Both databases checked;"
        " no replica fallback needed"
    )


def error_note(errors):
    if errors:
        return (
            " | Warning: "
            + "; ".join(errors)
        )

    return ""


def pacific_stamp(as_of):
    return as_of.astimezone(
        ZoneInfo("America/Los_Angeles")
    ).strftime("%Y-%m-%d %I:%M %p %Z")


# Questions 1 and 2
def historical_averages(sensors, title, unit, note=""):
    as_of = datetime.now(timezone.utc)

    oldest = as_of - timedelta(days=30)

    # Read and combine both independent databases.
    merged, errors = read_merged_samples(
        sensors,
        oldest,
        as_of
    )

    parts = []

    for label, duration in WINDOWS:
        start = as_of - duration

        total = 0.0
        count = 0
        covered = 0

        for sensor in sensors:
            rows = window_values(
                merged[sensor.topic],
                start
            )

            total += sum(
                value
                for minute, value, source in rows
            )

            count += len(rows)

            if near_complete(rows, start, as_of):
                covered += 1

        if count == 0:
            part = f"{label}: no readings"
        else:
            part = (
                f"{label}: {total / count:.2f} {unit}"
            )

        if covered < len(sensors):
            part += (
                f" (partial history: "
                f"{covered}/{len(sensors)} "
                f"sensors near-complete)"
            )

        parts.append(part)

    response = (
        title
        + " | "
        + " | ".join(parts)
    )

    response += source_note(
        sensors,
        merged,
        oldest
    )

    response += error_note(errors)

    if note:
        response += " | " + note

    response += (
        f" | As of {pacific_stamp(as_of)}"
    )

    return response


# Question 3: Compare both houses' electricity usage
def electricity_comparison():
    as_of = datetime.now(timezone.utc)

    start = as_of - timedelta(hours=24)

    # The same universal fallback applies here too.
    merged, errors = read_merged_samples(
        ELECTRICITY_SENSORS,
        start,
        as_of
    )

    results = []

    houses = [
        ("A", "House A (Ognjen)"),
        ("B", "House B (Eduardo)"),
    ]

    for house, name in houses:
        total_kwh = 0.0
        projected_kwh = 0.0

        counts = []
        coverage = []

        for sensor in ELECTRICITY_SENSORS:
            if sensor.owner != house:
                continue

            rows = window_values(
                merged[sensor.topic],
                start
            )

            amps = [
                value
                for minute, value, source in rows
            ]

            counts.append(len(amps))

            coverage.append(
                near_complete(rows, start, as_of)
            )

            if amps:
                # Estimated electrical energy:
                #
                # kWh = Amps * Volts * Hours / 1000
                #
                # Assume:
                # 120 V, power factor 1,
                # one-minute samples.

                total_kwh += (
                    sum(amps) * VOLTAGE / 60000
                )

                average_amps = (
                    sum(amps) / len(amps)
                )

                projected_kwh += (
                    average_amps
                    * VOLTAGE
                    * 24
                    / 1000
                )

        results.append({
            "name": name,
            "measured": total_kwh,
            "projected": projected_kwh,
            "counts": counts,
            "has_data": all(
                count > 0 for count in counts
            ),
            "near_complete": all(coverage),
        })

    a, b = results

    response = (
        f"{a['name']}: "
        f"{a['measured']:.2f} kWh "
        f"from available samples "
        f"(readings per device: {a['counts']})"
        " | "
        f"{b['name']}: "
        f"{b['measured']:.2f} kWh "
        f"from available samples "
        f"(readings per device: {b['counts']})"
    )

    if not a["has_data"] or not b["has_data"]:
        response += (
            " | Comparison unavailable:"
            " at least one device has no readings."
        )

    elif (
        not a["near_complete"]
        or not b["near_complete"]
    ):
        difference = abs(
            a["projected"] - b["projected"]
        )

        leader = (
            a["name"]
            if a["projected"] > b["projected"]
            else b["name"]
        )

        response += (
            " | Complete 24-hour comparison unavailable:"
            " partial history."
            " | Modeled 24-hour projections:"
            f" House A {a['projected']:.2f} kWh,"
            f" House B {b['projected']:.2f} kWh."
            f" Projected higher use: {leader}"
            f" by {difference:.2f} kWh"
            " (assumes constant average current)."
        )

    else:
        difference = abs(
            a["measured"] - b["measured"]
        )

        if difference < 0.001:
            response += (
                " | Approximately equal electricity usage."
            )
        else:
            leader = (
                a["name"]
                if a["measured"] > b["measured"]
                else b["name"]
            )

            response += (
                " | Approximate 24-hour result:"
                f" {leader} used"
                f" {difference:.2f} kWh more."
            )

    response += source_note(
        ELECTRICITY_SENSORS,
        merged,
        start
    )

    response += error_note(errors)

    response += (
        " | Assumes 120 V, power factor 1,"
        " one-minute samples."
    )

    response += (
        f" | As of {pacific_stamp(as_of)}"
    )

    return response


# Accept only the three required questions
def process_query(question):
    if question == MOISTURE_QUESTION:
        return historical_averages(
            MOISTURE_SENSORS,
            "Refrigerator moisture",
            "%"
        )

    if question == WATER_QUESTION:
        return historical_averages(
            WATER_SENSORS,
            "Dishwasher water per simulated one-minute cycle",
            "US gal",
            (
                "One sample is treated as a simulated "
                "cycle, not a measured full cycle."
            )
        )

    if question == ELECTRICITY_QUESTION:
        return electricity_comparison()

    return (
        "Sorry, this query cannot be processed. "
        "Please try a supported query."
    )


# TCP server
def run_server():
    with socket.socket(
        socket.AF_INET,
        socket.SOCK_STREAM
    ) as server:

        server.setsockopt(
            socket.SOL_SOCKET,
            socket.SO_REUSEADDR,
            1
        )

        server.bind((HOST, PORT))
        server.listen(5)

        print(
            f"Server listening on {HOST}:{PORT}..."
        )

        while True:
            connection, address = server.accept()

            print(f"Client connected: {address}")

            with connection:
                with connection.makefile(
                    "r",
                    encoding="utf-8"
                ) as incoming:

                    for line in incoming:
                        question = line.strip()

                        try:
                            response = process_query(question)

                        except Exception as error:
                            print(
                                f"Database/query error: {error}"
                            )

                            response = (
                                "The server could not complete "
                                "the database query."
                            )

                        connection.sendall(
                            (response + "\n").encode("utf-8")
                        )


if __name__ == "__main__":
    run_server()
