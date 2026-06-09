# graph-kyc-mix

Mixed KYC + graph analytics workspace built from `kyc-autopilot` and `sentinel-graph-ai`.

## What It Does

- runs KYC onboarding workflows with deterministic checks and audit logging
- seeds demo onboarding cases or accepts manual retail / corporate submissions
- generates synthetic AML monitoring graphs
- overlays a selected KYC case into the graph so onboarding risk can be viewed in network context

## Start

```bash
cd /Users/ersa3094/Documents/compliance/graph-kyc-mix
chmod +x start.sh
./start.sh
```

Default UI URL: `http://localhost:8503`

## Operating Mode

- local SQLite by default
- offline demo mode enabled by default
- synthetic graph exports written to `data/output/`

## Why This Shape

This first cut keeps KYC and graph analytics behind one Streamlit UI because it is the fastest way to validate the combined analyst workflow. If the prototype proves useful, the next step should be to separate the KYC engine into its own service/container while keeping the graph UI as the orchestration and visualization layer.
