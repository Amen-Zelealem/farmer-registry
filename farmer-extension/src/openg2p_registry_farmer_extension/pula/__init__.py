"""Pula (Mavuno) farmers from oan-pula-integration, as Farmer intakes.

The connector validates and maps Pula's payload onto this form's sections, and
posts each farmer to the Partner API as a signed envelope (data model
PULA_TO_FARMER_INTAKE, meta_data/site-configuration/61_pula_ingestion.sql), checked like
ODK's (odk/ingest.py). The enricher here does only what needs the registry.
"""
