# cecs327_assignment8_Group18
Group 18 Eduardo & Ognjen Assignment 8
This project connects DataNiz-generated smart-home sensor readings to a TCP
client/server application. The server reads two separate Neon PostgreSQL
databases, combines records for the requested time window, accounts for
forward-only DataNiz sharing, and returns a result to the client. It does not
copy the databases into a new central database.
Repository files
File	Purpose
client.py	Accepts the three supported questions and displays the server response.
server.py	Validates questions, queries both databases, combines readings, and calculates results.
database.py	Opens the House A and House B Neon connections. Running it directly lists record counts by topic.
requirements.txt	Lists the Python database and environment-variable dependencies.
env.placeholder	Template for the two Neon connection URLs. Copy it to .env and fill in the URLs.
gitignore.txt	Contains intended ignore rules. Rename this file to .gitignore so Git applies them.


Supported questions
The client accepts these exact questions (capitalization is ignored) and rejects
other input:
1. What is the average moisture inside our kitchen fridges in the past hours, week and month?
2. What is the average water consumption per cycle across our smart dishwashers in the past hour, week and month?
3. Which house consumed more electricity in the past 24 hours, and by how much?
The first two questions return past-hour, past-week, and past-30-day results in
one response. The third compares the two houses over the previous 24 hours.
Data sources and ownership
The server queries public.sensor_data_virtual in both Neon databases. The
current code maps each DataNiz topic and payload field to a sensor in
server.py's Sensor lists:
House	Owner	Device topics
House A	Ognjen	.../dishwasher, .../fridge1, .../fridge2
House B	Eduardo	.../dishwasher, .../refrigerator1, .../refrigerator2


Each sensor mapping includes its owner, topic, payload key, and any unit
conversion factor. Topic ownership—not the database that happens to contain a
row—determines which house receives credit for that reading.
Distributed records and partial replication
DataNiz sharing is forward-only: a receiving database gets shared readings only
from the time sharing begins. For each requested window, the server queries both
databases. It groups readings into minute buckets by topic, prefers the owner's
database when both databases contain a bucket, and uses the other database's
copy when the owner's copy is missing. This recovers historical rows without
double-counting shared rows.

The server estimates whether each sensor's history is near-complete by checking
that it has approximately 95% of the expected one-minute readings and that its
first and last readings are within five minutes of the requested window edges.
This is a coverage heuristic; it cannot prove that every reading between the
edges is present. The response identifies partial history and any database
query error.
Calculations and assumptions
Refrigerator moisture
Moisture values are averaged across both houses' four refrigerator moisture
sensors. DataNiz records these values as relative humidity percentages; the
code displays the average as %. The windows are rolling: one hour, seven days,
and 30 days. Neon timestamps are timezone-aware; response timestamps are shown
in Pacific time (America/Los_Angeles).
Dishwasher water
The two DataNiz sensors use different units:
- Ognjen's Dishwasher-WaterUsage value is liters used in one one-minute sample.
- Eduardo's Dishwasher_WaterFlow value is a flow rate in L/min. The code
  multiplies it by the one-minute sample duration to get liters for that sample.
The assignment model treats each one-minute sample as one simulated cycle;
these values do not represent measured full dishwasher wash cycles. The server
converts liters to US gallons using 1 US gal = 3.78541 L and averages the
sample-level cycle values.
Electricity
The ammeter sensors report current in amperes. For one-minute readings, the
server estimates energy as:
kWh = sum(amps × 120 volts × 1 minute) / 60,000
This assumes 120 V, a power factor of 1.0, and one-minute samples. If a house has
incomplete 24-hour coverage, the server also reports a projection based on its
average observed current, assuming that average stayed constant for 24 hours.
That projection is not a measured 24-hour total. Since these readings are
simulated and no normal-use baseline is configured, the comparison alone cannot
establish that a house's electricity use is unusually high.
DataNiz metadata status
The current server does not yet query public.sensor_data_metadata. Sensor
names, topics, ownership, and conversion factors are currently configured
manually in server.py. The Assignment 8 requirements call for using DataNiz
metadata to identify devices and their attributes. Add metadata loading and use
it in the server before describing this requirement as complete in a submission
or presentation.
Setup
Use Python 3.10 or later. From the repository folder, create and activate a
virtual environment, then install dependencies:
python -m venv .venv
Windows PowerShell:
.\.venv\Scripts\Activate.ps1
Copy-Item env.placeholder .env
macOS/Linux:
source .venv/bin/activate
cp env.placeholder .env
Before creating .env, rename gitignore.txt to .gitignore in the repository.
Otherwise Git will not apply those ignore rules and could stage your private
database credentials. Then create/edit .env and set:
- NEON_DATABASE_URL to Ognjen's Neon connection string (House A).
- PEER_NEON_DATABASE_URL to Eduardo's Neon connection string (House B).
Use a read-only database role when possible. Keep .env private and never
commit it to GitHub. The supplied env.placeholder contains placeholders only.
Before pushing, run git status --short and confirm .env is not listed.

Install packages:
pip install -r requirements.txt
Run the project
First, optionally check that both Neon databases are reachable and inspect their
topic counts:
python database.py
Start the TCP server:
python server.py
In a second terminal, start the client:
python client.py
The current server binds to 127.0.0.1 on TCP port 5001, so the client must
run on the same computer. To connect from a teammate's computer, change HOST
in server.py to 0.0.0.0, allow TCP port 5001 only on the team's trusted
network (such as Tailscale), and enter the server computer's reachable IP in the
client. Do not expose this unauthenticated, unencrypted TCP service to the public
internet.
