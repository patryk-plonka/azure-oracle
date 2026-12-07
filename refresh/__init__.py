"""Limitation-data refresh workflow (PRD v2).

An independent, operator-run application. It must never import the API
(``main``, ``auth``, FastAPI) and writes only limitation data plus its own
run-record tables. See AGENTS.md, "Refresh Workflow".
"""
